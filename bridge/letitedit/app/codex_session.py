"""Codex exec transport for the headless stage runner (T401).

Each turn is an exec process; subsequent turns resume the exact provider thread. A runner UUID has a private
working directory and receipt, because exec chooses its own thread UUID. Recovery can find a thread even if the
owner died before saving thread.started: Codex's session_meta names that unique directory. The user message in
Codex's own rollout is the delivery receipt, never a copy of what we wrote to stdin.

The ClaudeSession stream interface is shared, not its wire protocol. Native exec events are recorded unchanged;
normalized tool messages are kept separately for the existing review-round hand-off reader. No user config,
auth, skills or saved model choices are written. Only the per-run command config is used.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import tomllib
from pathlib import Path

from letitedit.app import ai_clis, claude_session, stage_files, web_research
from letitedit.core import call_records, hardware

# T407: exec stdin carries the start before the model works. Keep room for the stage
# on smaller-context settings: 640 KiB covers podsplit7's 560,744-byte all-manuals start
# with about 15% headroom; pointer-only manuals can fall back above the budget.
# This is application policy, not a provider maximum. Retain the native rollout receipt
# check; writing a large prompt to the pipe alone proves no delivery.
START_BUNDLE_BYTES = 655_360

MCP_TOOL_TIMEOUT_S = 3600
LONG_MCP_CALLS_SETTING = 'headless_codex_long_mcp_calls'
MCP_CALL_LIMIT_ENV = 'LETITEDIT_CALL_LIMIT_S'

_CLI_CACHE = {}
MEDIA_EXTENSIONS = set(claude_session.MEDIA_EXT) | {
    'png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp', 'tif', 'tiff', 'svg', 'webm', 'mpeg', 'mpg', 'ogg', 'opus', 'aiff', 'aif'}


class UnsupportedCLI(RuntimeError):
    """The installed program cannot supply the required exec protocol; no editing turn was started."""


def cli_info(exe, env=None, run=None):
    """Read version and advertised flags without a model, cached by executable identity. Never guess by version.

    Optional flags change across recent app/npm builds, including 0.167 and 0.172. Stable protocol flags are
    required; a missing one produces an actionable refusal before launching an editing turn.
    """
    try:
        stat = Path(exe).stat()
        key = (str(Path(exe).resolve()), stat.st_mtime_ns, stat.st_size)
    except OSError:
        key = None
    if key is not None and key in _CLI_CACHE:
        return dict(_CLI_CACHE[key])
    runner = run or subprocess.run
    environment = session_env(env)
    version = 'unknown version'
    try:
        with tempfile.TemporaryDirectory(prefix='letitedit-codex-cli-probe-') as cwd:
            def read(args):
                result = runner([str(exe), *args], env=environment, cwd=cwd, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=15)
                if result.returncode:
                    raise UnsupportedCLI(f'Codex {version}: could not read {" ".join(args)}. '
                                         'Install or update the Codex CLI, then retry.')
                return result.stdout or ''
            version = ' '.join(read(['--version']).split())[:120] or version
            root = read(['--help'])
            execute = read(['exec', '--help'])
            resume = read(['exec', 'resume', '--help'])
            sandbox = read(['sandbox', '--help'])
    except (OSError, subprocess.SubprocessError) as error:
        raise UnsupportedCLI(f'Could not inspect Codex {version}: {error}. '
                             'Check the Codex CLI installation, then retry.') from error

    def offered(text, flag):
        return re.search(r'(?<![\w-])' + re.escape(flag) + r'(?![\w-])', text) is not None
    requirements = ((root, ('-C', '--ask-for-approval')),
                    (execute, ('--json', '--model', '-c', '--skip-git-repo-check')),
                    (resume, ('--json', '--model', '-c')), (sandbox, ('--permission-profile',)))
    missing = sorted({flag for help_text, flags in requirements for flag in flags if not offered(help_text, flag)})
    if missing:
        raise UnsupportedCLI(f'{version} does not advertise the headless editing options: {", ".join(missing)}. '
                             'Update the Codex CLI, then retry. No editing turn was started.')
    info = {'version': version, 'no_daemon': offered(root, '--no-daemon'),
            'ignore_rules': offered(execute, '--ignore-rules')}
    if key is not None:
        _CLI_CACHE[key] = info
    return dict(info)


def session_env(env=None, extra=None):
    out = ai_clis.child_env(env)
    for key in list(out):
        if key.startswith(('CODEX_', 'T3CODE')) and key not in ('CODEX_HOME', 'CODEX_API_KEY'):
            out.pop(key)
    out.pop('LETITEDIT_OWNER', None)
    out.update({'PYTHONUTF8': '1', 'PYTHONIOENCODING': 'utf-8', **(extra or {})})
    return out


def _toml(value):
    if isinstance(value, dict):
        return '{' + ', '.join(json.dumps(str(k)) + ' = ' + _toml(v) for k, v in value.items()) + '}'
    if isinstance(value, (list, tuple)):
        return '[' + ', '.join(_toml(v) for v in value) + ']'
    return json.dumps(value, ensure_ascii=False)


def editing_policy(cwd, roots, policy=None):
    """Codex-native filesystem/network policy plus immutable, run-owned exec rules. Never write the user's home.

    Exact files avoid exposing private descendants of a granted directory. Newly created files are available
    immediately through the stage tools and in the native inventory at the next turn.
    Native rules deny deletion, every git invocation and package/install entry points; denied wins over user allows.
    """
    cwd = Path(cwd).resolve()
    layer = cwd / '.codex'
    rule_dir = layer / 'rules'
    rule_dir.mkdir(parents=True, exist_ok=True)
    (layer / 'config.toml').write_text('# letitedit run-owned policy layer\n', encoding='utf-8')
    commands = ('rm', 'rmdir', 'del', 'rd', 'erase', 'shred', 'Remove-Item', 'Clear-Content',
                'git', 'pip', 'pip3', 'uv', 'npm', 'npx', 'yarn', 'pnpm', 'bun', 'conda', 'mamba',
                'winget', 'choco', 'scoop', 'msiexec', 'apt', 'apt-get', 'dnf', 'brew', 'snap', 'flatpak')
    rules = []
    for name in commands:
        names = list(dict.fromkeys([name, name + '.exe', name.lower(), name.upper(),
                                    *([shutil.which(name)] if shutil.which(name) else [])]))
        rules.append('prefix_rule(pattern=[' + repr(names) + '], decision="forbidden", '
                     'justification="This unattended edit cannot delete, push or install. Use letitedit tools.")')
    for name in ('python', 'python3', 'py'):
        rules.append('prefix_rule(pattern=[' + repr([name, name + '.exe']) + ', "-m", '
                     '["pip", "ensurepip", "venv"]], decision="forbidden", '
                     'justification="Installation is not available in an unattended edit.")')
    rule_file = rule_dir / 'letitedit.rules'
    rule_file.write_text('\n'.join(rules) + '\n', encoding='utf-8')
    policy = policy or stage_files.StageFiles(cwd, artifacts=roots)
    filesystem = {':root': 'deny'}
    for path in policy.inventory():
        try:
            target = policy.path(path)
        except ValueError:
            continue
        # A literal profile entry must neither become a glob nor grant an alias's outside target.
        if path != target or not target.is_file() or any(c in str(target) for c in '*?[]'):
            continue
        filesystem[str(target)] = 'read'
        try:
            policy.path(target, write=True)
        except ValueError:
            continue
        filesystem[str(target)] = 'write'
    # The owner still creates the durable packets. None grants the model a directory or policy-layer capability.
    for name in ('receipt.json', 'work.json', 'initial-bundle.json', 'handoff.jsonl',
                 'process.log', 'diagnostics.log', 'launches.jsonl', call_records.STARTS):
        path = cwd / name
        if not path.exists():
            # Native Windows Codex treats a missing read-only path as a directory and materializes it. Create the
            # owner-written files first; otherwise work.json can become an unwritable directory on the first tool.
            initial = {'inflight': {}, 'pending': {}} if name == 'work.json' else \
                {'thread_id': None} if name == 'receipt.json' else {}
            path.write_text('' if name.endswith(('.jsonl', '.log')) else json.dumps(initial), encoding='utf-8')
    records = cwd / call_records.DIRECTORY
    records.mkdir(exist_ok=True)
    name = 'letitedit-edit-' + hashlib.sha256(str(cwd).encode()).hexdigest()[:16]
    profiles = {name: {'filesystem': filesystem, 'network': {'enabled': False}}}
    # A finishing session can have hundreds of existing media assets. Keep the path inventory in the run-owned
    # trusted config layer, not argv (Windows' command-line ceiling is 32767 characters).
    (layer / 'config.toml').write_text('permissions = ' + _toml(profiles) + '\n', encoding='utf-8')
    return {'default_permissions': name, 'projects': {str(cwd): {'trust_level': 'trusted'}}}


def write_mcp_config(path, python, server, env=None):
    """A run-owned copy of the plugin's server definition, with the stage's environment."""
    server_env = {'PYTHONUTF8': '1', 'PYTHONIOENCODING': 'utf-8', **(env or {})}
    if MCP_CALL_LIMIT_ENV not in server_env and MCP_CALL_LIMIT_ENV not in os.environ:
        settings_file = server_env.get('LETITEDIT_SETTINGS') or os.environ.get('LETITEDIT_SETTINGS')
        if hardware.settings(settings_file, create=False).get(LONG_MCP_CALLS_SETTING) is True:
            # The server answers before the MCP client's timeout.
            server_env[MCP_CALL_LIMIT_ENV] = str(MCP_TOOL_TIMEOUT_S)
    config = {'mcp_servers': {'letitedit': {
        'command': str(python), 'args': [str(server)],
        # Optional servers can miss the newer CLI's initial catalog after its one-second grace period.
        # A headless editing turn requires a live tool server; startup failure must stop before the model.
        'enabled': True, 'required': True, 'startup_readiness': 'connection',
        'env': server_env,
        'env_vars': [k for k in os.environ if k.startswith(('LETITEDIT_', 'QT_', 'CUDA_', 'HF_'))
                     and k != 'LETITEDIT_OWNER'],
        'startup_timeout_sec': 120, 'tool_timeout_sec': MCP_TOOL_TIMEOUT_S, 'default_tools_approval_mode': 'approve'}}}
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2), encoding='utf-8')
    return path


def command(exe, session_id, *, resume=False, mcp_config=None, model=None, effort=None, prompt_file=None,
            cwd, roots=(), policy=None, cli=None, web=False, **unused):
    """exec's per-invocation overrides. stdin carries the complete prompt, including large stage attachments.
    web: the research step's session, with Codex's own web search (web_research.CODEX_SEARCH); every other session
    has it disabled. The shell's network stays off either way (editing_policy)."""
    config = json.loads(Path(mcp_config).read_text(encoding='utf-8-sig')) if mcp_config else {}
    # Claude's strict MCP config has only our tools. Match it without editing the person's saved configuration.
    try:
        saved = tomllib.loads((Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex') /
                               'config.toml').read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        saved = {}
    config['mcp_servers'] = {**{key: {'enabled': False} for key in saved.get('mcp_servers', {})},
                             **config.get('mcp_servers', {})}
    config['plugins'] = {key: {'enabled': False} for key in saved.get('plugins', {})}
    instructions = Path(prompt_file).read_text(encoding='utf-8-sig') if prompt_file else ''
    instructions += ("\nThis is a headless editing run. " + stage_files.GUIDANCE + " " + web_research.RULE +
                     " Save stage text with letitedit_stage_write, including when a native command is refused. "
                     "Attached skills need no re-read. Never edit originals. Do not push Git, install "
                     "software or change saved settings. Before ending a turn, collect every tool call that "
                     "answered still working using letitedit_wait(call_id); do not repeat that original call. "
                     "Use the offered MCP tools directly for media, model and asset operations. "
                     "After a refused shell command, continue through the available MCP tools. Installed skills and "
                     "their reference files are available through letitedit_skill: sections=['letitedit-modes'] or "
                     "sections=['letitedit-modes/references/product-commercial.md'], using the needed skill/file.\n"
                     "\nFor a long letitedit MCP call in functions.exec, put this pragma on the first line "
                     "(use the host's lower cap if it has one):\n"
                     '// @exec: {"yield_time_ms": 60000}\n'
                     'If it returns "Script running with cell ID ...", call functions.wait with that same cell_id '
                     "and yield_time_ms: 60000 (or that cap). Keep the same long wait on that cell until it finishes. "
                     "Handle errors as soon as they arrive. On cancellation, stop waiting and use terminate: true "
                     "for a live cell. The cell_id belongs to functions.wait. A letitedit server reply that says "
                     "\"Still working\" has its own call_id for letitedit_wait. Use the same long cell yield when "
                     "calling letitedit_wait.\n"
                     "\nForward typed MCP images with image(block) so you can inspect the frames. "
                     "Keep base64 and serialized results out of text output. After awaiting the MCP call, "
                     "forward the content blocks as follows.\n"
                     "for (const block of result.content ?? []) {\n"
                     "  if (block.type === 'image') image(block);\n"
                     "  if (block.type === 'text') text(block.text);\n"
                     "}\n"
                     "If result.isError is true, surface the error immediately.\n")
    config.update(editing_policy(cwd, roots, policy))
    config.update({'model_reasoning_effort': effort or ai_clis.DEFAULT_CHOICE['codex'][1],
                   'approval_policy': 'never',
                   'developer_instructions': instructions, 'project_doc_max_bytes': 0,
                   'web_search': web_research.CODEX_SEARCH if web else 'disabled', 'notify': [],
                   'features': {'multi_agent': False, 'apps': False, 'view_image': False, 'memories': False,
                                # the research step reads the web: no shell for a page to steer (its tools are the
                                # research set's, called from code mode, and nothing that edits)
                                **({'shell_tool': False, 'unified_exec': False} if web else {})}})
    # Override this invocation only. Do not use exec's --ignore-user-config: on Codex 0.167.0-alpha.3.2 it also drops
    # the sandbox and MCP overrides (proved by native turn_context with an invalid model, no allowance used).
    # A desktop Codex may already have a shared server with different tools/permissions. This run owns its MCP
    # server and config, so it must not attach to that daemon.
    info = cli_info(exe) if cli is None else cli
    args = [str(exe)] + (['--no-daemon'] if info.get('no_daemon') else [])
    args += ['-C', str(cwd), '--ask-for-approval', 'never', 'exec']
    args += ['--json', '--skip-git-repo-check', '--model', model or ai_clis.DEFAULT_CHOICE['codex'][0]]
    for key, value in config.items():
        args += ['-c', key + '=' + _toml(value)]
    if resume:
        args += ['resume', str(session_id)]
    return args + ['-']


def _homes(homes=None, env=None):
    if homes:
        return [Path(h) if (Path(h) / 'sessions').is_dir() or Path(h).name == '.codex'
                else Path(h) / '.codex' for h in homes]
    return [Path((env or os.environ).get('CODEX_HOME') or Path.home() / '.codex')]


def _rows(path):
    try:
        with open(path, encoding='utf-8-sig', errors='replace') as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    yield row
    except OSError:
        return


def session_log(session_id, homes=None, *, folder=None, env=None):
    """Native rollout for a provider id or a runner id; an interrupted mapping is recovered by its unique cwd."""
    if not session_id:
        return None
    receipt = Path(folder) / 'codex-sessions' / session_id if folder is not None else None
    provider = session_id
    if receipt:
        try:
            provider = json.loads((receipt / 'receipt.json').read_text(encoding='utf-8-sig'))['thread_id'] or provider
        except (OSError, ValueError, KeyError):
            pass
    for home in _homes(homes, env):
        found = next((p for p in (home / 'sessions').glob(f'*/*/*/*{provider}.jsonl') if p.is_file()), None)
        if found:
            return found
        if receipt and receipt.is_dir():
            # Only needed after an owner died before thread.started was persisted. Inspect just the metadata line.
            for path in (home / 'sessions').glob('*/*/*/*.jsonl'):
                first = next(_rows(path), {})
                if first.get('type') == 'session_meta' and \
                        os.path.normcase(str((first.get('payload') or {}).get('cwd', ''))) == \
                        os.path.normcase(str(receipt)):
                    return path
    return None


def provider_id(log):
    return next((r.get('payload', {}).get('id') for r in _rows(log)
                 if r.get('type') == 'session_meta'), None) if log else None


def delivered(log, digest, size):
    """Thread identity alone is not delivery. Match a complete user message against the prepared packet."""
    return any(len(text.encode('utf-8')) == size and hashlib.sha256(text.encode('utf-8')).hexdigest() == digest
               for text in user_texts(log))


def user_texts(log):
    return [''.join(str(p.get('text') or '') for p in (r.get('payload') or {}).get('content') or []
                    if isinstance(p, dict)) for r in _rows(log) if r.get('type') == 'response_item'
            and r.get('payload', {}).get('type') == 'message' and r['payload'].get('role') == 'user'] if log else []


def _work_path(folder, session_id, namespace='codex-sessions'):
    return Path(folder) / namespace / session_id / 'work.json'


def _read_work(path):
    try:
        work = json.loads(path.read_text(encoding='utf-8-sig'))
    except FileNotFoundError:
        return {'inflight': {}, 'pending': {}}
    if not isinstance(work, dict) or any(not isinstance(work.get(k, {}), dict) for k in ('inflight', 'pending')):
        raise ValueError('Invalid work ledger')
    if set(work) - {'inflight', 'pending', 'collected'} or not isinstance(work.get('collected', []), list):
        raise ValueError('Invalid work ledger receipts')
    if any(not isinstance(row, dict) or not isinstance(row.get('receipt'), dict)
           for row in work.get('collected', [])):
        raise ValueError('Invalid collection receipt')
    if any(not isinstance(call, dict) or not isinstance(call.get('arguments', {}), dict)
           for k in ('inflight', 'pending') for call in work.get(k, {}).values()):
        raise ValueError('Invalid recorded call')
    return work


def _write_work(path, work):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(work), encoding='utf-8')
    os.replace(temp, path)


def _write_receipt(path, thread_id):
    """Retry only the atomic swap when a Windows reader briefly blocks deletion of the old receipt."""
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps({'thread_id': thread_id}), encoding='utf-8')
    delays = (0.05, 0.1, 0.2, 0.4, 0.4)  # Six attempts, at most 1.15 s of waits; never repeat a provider turn.
    for attempt in range(len(delays) + 1):
        try:
            os.replace(temp, path)
            return
        except OSError as error:
            if getattr(error, 'winerror', None) not in (5, 32, 33) or attempt == len(delays):
                raise
            time.sleep(delays[attempt])


def unresolved(folder, session_id, *, namespace='codex-sessions'):
    """Durable unfinished calls, including a crash while a tool exchange was in flight. Absence is not collection."""
    path = _work_path(folder, session_id, namespace)
    try:
        work = _read_work(path)
    except (OSError, ValueError):
        return {'unreadable': str(path)}
    pending = {k: work[k] for k in ('inflight', 'pending') if work.get(k)}
    unseen = [row for row in work.get('collected', []) if not row.get('receipt', {}).get('seen_by_ai')]
    if unseen:
        pending['collected'] = unseen
    return pending


def acknowledge_recovery(folder, session_id, supplied, *, namespace='codex-sessions'):
    """Only receipts supplied in the confirmed AI recovery turn become observed; other work stays unresolved."""
    path = _work_path(folder, session_id, namespace)
    work = _read_work(path)
    for row in work.get('collected', []):
        if row in supplied.get('collected', []):
            row['receipt'].update(seen_by_ai=True, via='recovery_turn')
    _write_work(path, work)


def reconcile(folder, session_id, job_result, *, namespace='codex-sessions'):
    """Read terminal durable jobs/calls; runner-only receipts still require an AI recovery turn."""
    path = _work_path(folder, session_id, namespace)
    try:
        work = _read_work(path)
        changed = False
        used_calls = {row['result']['server_call_id'] for row in work.get('collected', [])
                      if row.get('result', {}).get('server_call_id')}
        for bucket in ('inflight', 'pending'):
            for ident, call in list(work.get(bucket, {}).items()):
                result = None
                if call.get('job_id') or (call.get('arguments') or {}).get('job_id'):
                    result = job_result(call)
                elif bucket == 'inflight':
                    result = call_records.finished_result(path.parent, call)
                    # A successful status read of a running job is still unfinished work.
                    if result and call.get('tool', '').split('__')[-1] == 'letitedit_wait' and any(
                            row.get('state') not in ('done', 'failed', 'error', 'cancelled', 'interrupted')
                            for row in _job_records(result.get('tool_result') or json.loads(
                                Path(result['tool_result_file']).read_text(encoding='utf-8-sig'))) if 'state' in row):
                        result = None
                if result is None:
                    continue
                if result.get('server_call_id'):
                    if result['server_call_id'] in used_calls:
                        continue
                    used_calls.add(result['server_call_id'])
                work.setdefault('collected', []).append({
                    'bucket': bucket, 'id': ident, **call, 'result': result,
                    'receipt': {'by': 'runner', 'seen_by_ai': False, 'at': time.time()}})
                del work[bucket][ident]
                changed = True
        if changed:
            _write_work(path, work)
    except (OSError, ValueError, KeyError, TypeError):
        return {'unreadable': str(path)}
    return unresolved(folder, session_id, namespace=namespace)


def _default_spawn(args, env, cwd):
    return subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            env=env, cwd=str(cwd), creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) |
                            getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))


def _job_records(result):
    """Jobs in MCP structured content or JSON text, including results returned by wait."""
    if isinstance(result, dict):
        if 'job_id' in result or ('state' in result and 'id' in result):
            yield result
        for key, value in result.items():
            if key == 'text' and isinstance(value, str):
                try:
                    yield from _job_records(json.loads(value))
                except ValueError:
                    pass
            elif isinstance(value, (dict, list)):
                if key == 'job' and isinstance(value, dict) and 'state' in value and not (
                        'job_id' in value or 'id' in value):
                    yield value
                yield from _job_records(value)
    elif isinstance(result, list):
        for value in result:
            yield from _job_records(value)


class CodexSession(claude_session.ClaudeSession):
    """The runner's send/wait_echo/turn/close interface over one exec per turn, resumed by native thread UUID."""

    def __init__(self, args, env, cwd, *, session_id, folder, homes=None, roots=(), policy=None, spawn=None, on_event=None):
        self.logical_id, self.folder, self.homes = session_id, Path(folder), homes
        self.receipt_dir = self.folder / 'codex-sessions' / session_id
        self.receipt_dir.mkdir(parents=True, exist_ok=True)
        self.native_id = provider_id(session_log(session_id, homes, folder=folder, env=env))
        self._base_args, self._spawn_fn = list(args), spawn or _default_spawn
        self._closed, self._ready, self._sent_text = False, False, ''
        self._native_users = 0
        self._pending_long = set()
        self._work = {'inflight': {}, 'pending': {}, **_read_work(_work_path(folder, session_id))}
        self._pending_long.update(self._work['pending'])
        self.audit = self.receipt_dir / 'handoff.jsonl'
        self._record_launch(args)
        super().__init__(args, env, cwd, roots=roots, policy=policy, spawn=self._spawn_fn, on_event=on_event)

    def _record_launch(self, args):
        with open(self.receipt_dir / 'launches.jsonl', 'a', encoding='utf-8') as stream:
            stream.write(json.dumps({'at': time.time(), 'args': list(args)}, ensure_ascii=False) + '\n')

    def _emit(self, message):
        super()._handle(message)
        with open(self.audit, 'a', encoding='utf-8') as stream:
            stream.write(json.dumps(message, ensure_ascii=False) + '\n')
        self._events.put((message, self.holding()))

    def _save_work(self):
        _write_work(_work_path(self.folder, self.logical_id), self._work)

    def reconcile(self, job_result):
        # Drain and join the ended exec reader before changing its ledger; it must not overwrite these receipts.
        self._end_process(wait_s=10)
        work = reconcile(self.folder, self.logical_id, job_result)
        if 'unreadable' not in work:
            self._work = _read_work(_work_path(self.folder, self.logical_id))
            self._pending_long = set(self._work.get('pending', {}))
        return work

    def acknowledge_recovery(self, supplied):
        self._end_process(wait_s=10)
        acknowledge_recovery(self.folder, self.logical_id, supplied)
        self._work = _read_work(_work_path(self.folder, self.logical_id))

    def _collect_seen(self, name, arguments, current):
        """A successful original/status/wait result also answers its older pending exchange; an error never does."""
        short = name.split('__')[-1]
        for bucket in ('inflight', 'pending'):
            for ident, call in list(self._work[bucket].items()):
                if bucket == 'inflight' and ident == current:
                    continue
                same = short in ('letitedit_fix', 'letitedit_export_job', 'letitedit_jobs') and \
                    arguments.get('job_id') and arguments['job_id'] == (
                        call.get('job_id') or (call.get('arguments') or {}).get('job_id'))
                if short == 'letitedit_jobs':
                    same = same and arguments.get('action') == 'status'
                waited = bucket == 'pending' and short == 'letitedit_wait' and ident == arguments.get('call_id')
                # A duplicate can get a pending token while its original caller is still waiting.
                # Match Calls.call's exact JSON key, including omitted arguments and JSON value types.
                original = bucket == 'pending' and name == call.get('tool') and \
                    json.dumps(arguments, sort_keys=True, default=str) == \
                    json.dumps(call.get('arguments') or {}, sort_keys=True, default=str)
                if same or waited or original:
                    self._work.setdefault('collected', []).append({
                        'bucket': bucket, 'id': ident, **call,
                        'result_record': {'file': str(self.audit), 'tool_use_id': current},
                        'receipt': {'by': 'ai', 'seen_by_ai': True, 'at': time.time()}})
                    del self._work[bucket][ident]
                    if bucket == 'pending':
                        self._pending_long.discard(ident)

    def _record_work(self, bucket, ident, call):
        if bucket == 'inflight':
            call = {**call, 'server_call': call_records.start_exchange(
                self.receipt_dir, call['tool'], call.get('arguments') or {})}
        if bucket == 'pending' and ident in self._work[bucket] and \
                call.get('tool', '').split('__')[-1] == 'letitedit_wait' and \
                (call.get('arguments') or {}).get('call_id') == ident:
            # A still-working wait observes the existing operation; it never owns its token.
            return
        if ident in self._work[bucket] and self._work[bucket][ident] != call:
            # exec and its restarted server can reuse local ids. Keep unrelated unanswered exchanges.
            old = str(ident) + ':uncollected'
            while old in self._work[bucket]:
                old += ':uncollected'
            self._work[bucket][old] = self._work[bucket].pop(ident)
            if bucket == 'pending':
                self._pending_long.add(old)
        self._work[bucket][ident] = call

    def _read(self):
        last_text, failure, diagnostics, completed = '', None, [], False
        try:
            for raw in self.proc.stdout:
                shown = raw.decode('utf-8', 'replace') if isinstance(raw, bytes) else str(raw)
                with open(self.receipt_dir / 'process.log', 'a', encoding='utf-8') as stream:
                    stream.write(shown)
                try:
                    row = json.loads(raw)
                except (ValueError, TypeError):
                    line = raw.decode('utf-8', 'replace').strip() if isinstance(raw, bytes) else str(raw).strip()
                    if line:
                        with open(self.receipt_dir / 'diagnostics.log', 'a', encoding='utf-8') as stream:
                            stream.write(line + '\n')
                        diagnostics = (diagnostics + [line[:500]])[-4:]
                    continue
                if not isinstance(row, dict):
                    continue
                if self.on_event:
                    try:
                        self.on_event(row)
                    except Exception:  # noqa: BLE001 - logging never stops the transport
                        pass
                kind, item = row.get('type'), row.get('item') or {}
                if kind == 'thread.started':
                    if self.native_id and self.native_id != row.get('thread_id'):
                        self._emit({'type': 'system', 'subtype': 'init', 'session_id': row.get('thread_id')})
                        continue
                    self.native_id = row.get('thread_id')
                    _write_receipt(self.receipt_dir / 'receipt.json', self.native_id)
                    self._emit({'type': 'system', 'subtype': 'init', 'session_id': self.logical_id})
                elif kind in ('error', 'turn.failed'):
                    error = row.get('error') or row
                    failure = str(error.get('message') or error) if isinstance(error, dict) else str(error)
                    # A recoverable stream error can precede a successful turn.completed.
                elif kind == 'item.completed' and item.get('type') == 'agent_message':
                    last_text = item.get('text') or last_text
                    self._emit({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': last_text}]}})
                elif kind in ('item.started', 'item.completed') and item.get('type') in \
                        ('mcp_tool_call', 'command_execution'):
                    ident = item.get('id')
                    name = item.get('tool') or 'Bash'
                    if kind == 'item.started':
                        if item.get('type') == 'mcp_tool_call':
                            self._record_work('inflight', ident, {'tool': name, 'arguments': item.get('arguments') or {}})
                            self._save_work()
                        self._emit({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': ident,
                                    'name': name, 'input': item.get('arguments') or
                                    {'command': item.get('command', '')}}]}})
                    else:
                        result = item.get('result') or item.get('error') or item.get('aggregated_output') or ''
                        failed = bool(item.get('error') or item.get('status') == 'failed' or
                                      (isinstance(result, dict) and (result.get('isError') or result.get('is_error'))))
                        if item.get('type') == 'mcp_tool_call':
                            content = result.get('content', []) if isinstance(result, dict) else []
                            text = '\n'.join(str(p.get('text', '')) for p in content if isinstance(p, dict))
                            pending = re.search(r'call_id=["\']([^"\']+)', text) if text.startswith('Still working') else None
                            records = list(_job_records(result))
                            states = [job['state'] for job in records if 'state' in job]
                            existing = self._work['inflight'].get(ident, {})
                            call = {'tool': name, 'arguments': item.get('arguments') or {}}
                            matches = existing.get('tool') == name and existing.get('arguments') == call['arguments']
                            if matches and 'server_call' in existing:
                                call['server_call'] = existing['server_call']
                            status_call = 'job_id' in call['arguments'] or \
                                name.split('__')[-1] == 'letitedit_wait'
                            running = status_call and any(
                                state not in ('done', 'failed', 'error', 'cancelled', 'interrupted')
                                for state in states)
                            returned_ids = {job['job_id'] for job in records if job.get('job_id')}
                            if not failed and len(returned_ids) == 1:
                                call['job_id'] = returned_ids.pop()
                            if pending:
                                self._pending_long.add(pending[1])
                                self._record_work('pending', pending[1], call)
                            elif not failed and not running:
                                self._collect_seen(name, item.get('arguments') or {}, ident)
                            if matches:
                                if 'server_call' in call:
                                    call_records.update_exchange(self.receipt_dir, call['server_call'],
                                                                 name, call['arguments'], seen=True)
                                if running:
                                    self._work['inflight'][ident] = call
                                else:
                                    self._work['inflight'].pop(ident, None)
                                    if not failed and not pending and not status_call and call.get('job_id'):
                                        # Submission is answered; the job lifecycle belongs to the runner's gates.
                                        self._work.setdefault('collected', []).append({
                                            'bucket': 'inflight', 'id': ident, **call,
                                            'result_record': {'file': str(self.audit), 'tool_use_id': ident},
                                            'receipt': {'by': 'ai', 'seen_by_ai': True, 'at': time.time()}})
                            self._save_work()
                        self._emit({'type': 'user', 'message': {'content': [{'type': 'tool_result',
                                    'tool_use_id': ident, 'content': json.dumps(result),
                                    'is_error': failed}]}})
                elif kind == 'turn.completed':
                    completed = True
                    pending = bool(self._pending_long)
                    self._emit({'type': 'result', 'subtype': 'uncollected_work' if pending else 'success',
                                'result': ('Codex ended its turn before collecting still-working tool calls: ' +
                                           ', '.join(sorted(self._pending_long))) if pending else last_text,
                                'is_error': pending, 'usage': row.get('usage')})
                    failure = None
        except (OSError, ValueError) as error:
            failure = f'Codex transport could not record tool state: {type(error).__name__}: {error}'
        finally:
            if not completed and not failure and diagnostics:
                failure = '\n'.join(diagnostics)
            if failure:
                if re.search(r'not signed in|sign in again|refresh.token', failure, re.I):
                    self._emit({'type': 'assistant', 'error': 'authentication_failed', 'message': {
                        'content': [{'type': 'text', 'text': failure}]}})
                self._emit({'type': 'result', 'subtype': 'error', 'result': failure, 'is_error': True})
            self._events.put((None, False))

    def send(self, text):
        if self._closed:
            return None
        if self._ready:
            # exec's process ends at each turn. Join before reusing the adapter so no event from the old process
            # crosses into the next turn, and never use --last (it could resume somebody else's conversation).
            self._end_process(wait_s=10)
            if not self.native_id:
                return None
            editing_policy(self.cwd, self.roots, self.policy)
            args = list(self._base_args)
            if 'resume' in args:
                pos = args.index('resume')
                del args[pos:pos + 2]
            args[-1:-1] = ['resume', self.native_id]
            sent, replayed, steps = list(self.sent), list(self.replayed), self.steps
            self._record_launch(args)
            super().__init__(args, self.env, self.cwd, roots=self.roots, policy=self.policy, spawn=self._spawn_fn,
                             on_event=self.on_event)
            self.sent, self.replayed, self.steps = sent, replayed, steps
            self._ready = False
        self._sent_text = text
        self._native_users = len(self._user_texts())
        digest = hashlib.sha256(text.encode('utf-8')).hexdigest()
        if not self._write(text.encode('utf-8')):
            return None
        self.proc.stdin.close()                 # exec reads its entire prompt before starting
        self.sent.append(digest)
        return digest

    def _user_texts(self):
        log = session_log(self.logical_id, self.homes, folder=self.folder, env=self.env)
        return user_texts(log)

    def wait_echo(self, seen, timeout_s, check=None, every_s=0.2):
        end = time.monotonic() + timeout_s
        while True:
            if check:
                check()
            users = self._user_texts()
            if len(users) > self._native_users:
                # Codex may put environment/skill messages before the prompt. Only the actual message text counts.
                fresh = users[self._native_users:]
                if self._sent_text in fresh:
                    self.replayed.append((hashlib.sha256(self._sent_text.encode('utf-8')).hexdigest(), self._sent_text))
                    return self._sent_text
            if self.proc.poll() is not None or time.monotonic() >= end:
                if len(users) > self._native_users:
                    text = users[-1]
                    self.replayed.append((hashlib.sha256(text.encode('utf-8')).hexdigest(), text))
                    return text
                return None
            time.sleep(every_s)

    def alive(self):
        return not self._closed and (self._ready or super().alive())

    def turn(self, limit_s, **kwargs):
        result = super().turn(limit_s, **kwargs)
        self._ready = result['ended'] == 'result'
        return result

    def close(self, wait_s=None):
        self._closed = True
        return self._end_process(wait_s)

    def _end_process(self, wait_s=None):
        result = super().close(wait_s=wait_s)
        for name in ('stdout', 'stderr'):
            stream = getattr(self.proc, name, None)
            if stream:
                stream.close()
        return result
