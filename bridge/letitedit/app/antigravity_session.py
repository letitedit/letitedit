"""Pinned Google agy ACP for headless stage runs (T405). The on-screen connector is independent.

Only official ACP, an app-owned notice, a private Gemini home and explicit no-credit permission.
ACP responses/updates, rather than stdin writes, supply delivery receipts. Interrupted unacknowledged
prompts stay uncertain and are never silently replayed into a new conversation.
"""
from __future__ import annotations

import configparser
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import tempfile
import threading
import time
import urllib.request

from letitedit.app import acp_client, ai_antigravity, ai_clis, antigravity_budget, claude_session, codex_session, stage_files
from letitedit.core import paths, host, call_records

VERSION = '1.5.20'
SHA256 = '60c16388d756f661f0286eef2a1911bda8d6e4ed82e810eee528803b2fed709d'
SIZE = 246657264
# Resolved from Google's installer manifest. Never follow a mutable latest release at launch.
URL = 'https://storage.googleapis.com/antigravity-public/antigravity-cli/1.5.20-6722198040346624/windows-x64/cli_windows_x64.exe'
NAMESPACE = 'antigravity-sessions'
BILLING = json.dumps({'useG1Credits': False, 'agentMode': '', 'toolPermission': 'strict',
                      'allowNonWorkspaceAccess': False, 'notifications': False}, separators=(',', ':'))
UnsupportedCLI = codex_session.UnsupportedCLI
READ = {'read_file', 'view_file', 'list_dir', 'list_directory', 'find_by_name', 'grep_search',
        'read_resource', 'view_file_outline', 'view_code_item'}
WRITE = {'write_file', 'write_to_file', 'replace_file_content', 'multi_replace_file_content', 'edit_file'}
TEST_ACTIVATION = 'LETITEDIT_TEST_ANTIGRAVITY_HEADLESS'
INACTIVE_REASON = 'Antigravity background runs are not activated'


def activation_allowed():
    """The selected engine's capability holds every headless entry; unrelated AIs cannot enable it.

    The explicit test-only environment override is for an orchestrator-approved proof, never a job setting.
    """
    return (ai_clis.AIS.get('antigravity', {}).get('can', {}).get('background') is True or
            os.environ.get(TEST_ACTIVATION) == '1')


def require_activation():
    if not activation_allowed():
        raise ValueError(f'{INACTIVE_REASON}; this run uses the window.')


def notice_accepted(settings=None):
    """Read QSettings' persisted choice only. A job's notice_seen flag is never consent."""
    appdata = (settings or {}).get('appdata') or os.environ.get('LETITEDIT_APPDATA') or Path(paths.install_root()) / 'appdata'
    try:
        ini = configparser.ConfigParser(interpolation=None, strict=True)
        ini.read(Path(appdata) / 'letitedit-choices.ini', encoding='utf-8-sig')
        return ini.get('connect', 'antigravity\\notice_seen', fallback='').lower() == 'true'
    except (OSError, ValueError, configparser.Error):
        return False


def require_notice(settings=None):
    if not notice_accepted(settings):
        raise ValueError('Open Connect Your AI and accept the Antigravity notice before a background or Studio run.')


def verify_binary(exe):
    digest = hashlib.sha256()
    with open(exe, 'rb') as stream:
        for part in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(part)
    if Path(exe).stat().st_size != SIZE or digest.hexdigest() != SHA256:
        raise UnsupportedCLI(f'Headless Antigravity requires Google agy {VERSION} with the pinned SHA-256. '
                             'The installed program was refused before a prompt.')


def ensure_cli(settings=None):
    """First-use official download only; never use the on-screen connector or search T3's tools."""
    require_activation()
    target = ai_clis.ai_home('antigravity', settings) / 'headless' / VERSION / 'agy.exe'
    if target.is_file():
        verify_binary(target)
        return str(target)
    if not host.WINDOWS or not URL:
        raise UnsupportedCLI('The pinned Google agy headless download is not available for this installation.')
    target.parent.mkdir(parents=True, exist_ok=True)
    pending = target.with_suffix('.download')
    try:
        with urllib.request.urlopen(URL, timeout=120) as source, open(pending, 'wb') as out:
            count = 0
            for block in iter(lambda: source.read(1024 * 1024), b''):
                count += len(block)
                if count > SIZE:
                    raise UnsupportedCLI('Google agy download exceeded its pinned size.')
                out.write(block)
        verify_binary(pending)
        os.replace(pending, target)
    finally:
        pending.unlink(missing_ok=True)
    return str(target)


def command(exe, session_id, *, cwd, settings=None, **unused):
    require_activation()
    require_notice(settings)
    profile = ai_clis.profile('antigravity', settings).resolve()
    return [str(exe), '--settings', BILLING, 'acp', '--gemini-dir', str(profile),
            '--app-data-dir', 'antigravity-cli', '--include-default-customizations=false']


def session_env(env=None, extra=None):
    out = ai_clis.child_env(env)
    out.update(extra or {})
    out = {k: v for k, v in out.items() if not ai_antigravity.STRIP.search(k)}
    out.pop('LETITEDIT_OWNER', None)
    out.update({'PYTHONUTF8': '1', 'PYTHONIOENCODING': 'utf-8', 'AGY_ACP_FORCE_FILE_STORAGE': '1',
                'BROWSER': 'cmd /c exit 0' if host.WINDOWS else '/bin/false'})
    return out


def write_mcp_config(path, python, server, env=None):
    environment = {'PYTHONUTF8': '1', 'PYTHONIOENCODING': 'utf-8', 'LETITEDIT_ACTOR': 'antigravity',
                   **(env or {}), 'LETITEDIT_CALL_LIMIT_S': '150'}
    value = [{'name': 'letitedit', 'command': str(python), 'args': [str(server)],
              'env': [{'name': k, 'value': str(v)} for k, v in environment.items() if k != 'LETITEDIT_OWNER']}]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value), encoding='utf-8')
    return Path(path)


def tool_name(call):
    meta = (call.get('_meta') or {}).get('mcp') or {}
    if meta.get('server') == 'letitedit' and str(meta.get('tool', '')).startswith('letitedit_'):
        return 'mcp__letitedit__' + meta['tool']
    title = str(call.get('title') or '')
    found = re.fullmatch(r'Run (\w+)\??', title)
    name = str(call.get('name') or (found[1] if found else title))
    if re.fullmatch(r'mcp_letitedit_letitedit_\w+', name):
        return 'mcp__letitedit__' + name[len('mcp_letitedit_'):]
    return name


def tool_input(call):
    value = call.get('rawInput') or {}
    return value.get('arguments', value) if isinstance(value, dict) else {}


def _result_value(value):
    """agy supplies rawOutput and MCP content text as JSON strings as well as objects."""
    if isinstance(value, str):
        try:
            return _result_value(json.loads(value))
        except ValueError:
            return value
    if isinstance(value, dict):
        return {k: _result_value(v) if k in ('text', 'content', 'structuredContent') else v
                for k, v in value.items()}
    if isinstance(value, list):
        return [_result_value(v) for v in value]
    return value


def _result_failed(value):
    if isinstance(value, dict):
        return bool(value.get('isError') or value.get('is_error')) or any(
            _result_failed(v) for v in value.values() if isinstance(v, (dict, list)))
    return isinstance(value, list) and any(_result_failed(v) for v in value)


def _result_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return _result_text(value.get('text', value.get('content', [])))
    return '\n'.join(_result_text(v) for v in value) if isinstance(value, list) else ''


def decide(call, roots, protected=(), *, private=(), cwd=None, policy=None):
    name, inputs = tool_name(call), tool_input(call)
    if name.startswith('mcp__letitedit__'):
        return True, ''
    if not isinstance(inputs, dict):
        return False, stage_files.DENIED
    access = policy or stage_files.StageFiles(cwd or Path.cwd(), artifacts=roots, private=private)
    if name in READ:
        # Enumeration/search can include hidden credential children. Keep these on the trusted
        # media/skill tools; native reads are single stage-artifact files with an explicit path.
        names = ('AbsolutePath', 'Path', 'file_path', 'path')       # read_file sends Path
        target = next((inputs[k] for k in names if inputs.get(k)), None)
        spelled = {n.lower() for n in names} | {'filepath', 'targetfile', 'uri'}    # any spelling agy might read instead
        if name in ('read_file', 'view_file') and isinstance(target, str):
            try:
                for k in inputs:
                    if k in names or str(k).lower() in spelled:
                        access.path(inputs[k])
                return True, ''
            except ValueError:
                pass
        return False, stage_files.DENIED
    if name in WRITE:
        target = inputs.get('TargetFile') or inputs.get('file_path') or inputs.get('path')
        if target:
            try:
                target = access.path(target, write=True)
                for key in ('TargetFile', 'file_path', 'path'):
                    if key in inputs and access.path(inputs[key], write=True) != target:
                        raise ValueError
            except ValueError:
                return False, 'The requested write path could not be resolved safely.'
            protected = [Path(p).resolve() for p in protected]
            reserved = {'work.json', 'receipt.json', 'initial-bundle.json', 'handoff.jsonl', 'launches.jsonl',
                        'native.jsonl', 'mcp.json', 'stream.jsonl', 'call-starts.jsonl'}
            if claude_session._inside(target, roots) and not any(target == p or target.is_relative_to(p)
                                                               for p in protected) and \
                    target.name not in reserved and 'server-calls' not in target.parts and \
                    target.suffix.lstrip('.').lower() not in codex_session.MEDIA_EXTENSIONS:
                return True, ''
    return False, 'This unattended run permits reads, letitedit tools and stage artifact writes only; shell, delete, git, installs and outside writes are refused.'


READING_ONLY = 'This turn is for reading the manuals only: the work comes in a later message.'
COLLECT_ASKS = 2        # follow-ups in one turn asking to collect calls the tool server is still running


def session_log(session_id, homes=None, *, folder, **unused):
    path = Path(folder) / NAMESPACE / str(session_id) / 'native.jsonl'
    return path if path.is_file() else None


def provider_id(log):
    return next((r.get('sessionId') for r in codex_session._rows(log) if r.get('type') == 'session'), None) if log else None


def user_texts(log):
    return [r['text'] for r in codex_session._rows(log) if r.get('type') == 'delivered'] if log else []


def delivered(log, digest, size):
    return any(len(t.encode('utf-8')) == size and hashlib.sha256(t.encode('utf-8')).hexdigest() == digest
               for t in user_texts(log))


def taken(log):
    """The checksums of the messages this session got whole and whose turn then ended without an error."""
    found, sent, whole = set(), None, False
    for row in codex_session._rows(log) if log else ():
        if row.get('type') == 'prompt_sent':
            sent, whole = row.get('sha256'), False
        elif row.get('type') == 'delivered':
            whole = hashlib.sha256(row['text'].encode('utf-8')).hexdigest() == sent
        elif row.get('type') == 'turn':
            if whole and not row.get('error') and (row.get('answer') or {}).get('stopReason') in (None, 'end_turn'):
                found.add(sent)
            whole = False
    return found


def attempts(log, digest):
    """How many times this session was sent the message with this checksum."""
    return sum(r.get('type') == 'prompt_sent' and r.get('sha256') == digest
               for r in codex_session._rows(log)) if log else 0


def uncertain_delivery(log, manuals=()):
    """An interrupted prompt without a provider receipt is uncertain, never permission to replay an edit. `manuals`:
    checksums of messages that hold no work (stage_start's `ahead`), which may be sent again."""
    rows = list(codex_session._rows(log)) if log else []
    sent = [r for r in rows if r.get('type') == 'prompt_sent' and r.get('sha256') not in manuals]
    return any(not delivered(log, r.get('sha256'), r.get('bytes')) for r in sent)


def unresolved(folder, session_id):
    return codex_session.unresolved(folder, session_id, namespace=NAMESPACE)


def reconcile(folder, session_id, job_result):
    return codex_session.reconcile(folder, session_id, job_result, namespace=NAMESPACE)


class AntigravitySession(codex_session.CodexSession):
    """ACP adapter using the runner's stream interface and its existing durable-work accounting helpers."""

    def __init__(self, args, env, cwd, *, session_id, folder, roots=(), settings=None, resume=False,
                 mcp_config=None, model=None, effort=None, prompt_file=None, spawn=None, homes=None, policy=None):
        require_activation()
        if list(args)[1:4] != ['--settings', BILLING, 'acp']:
            raise ValueError('Required no-credit billing setting is missing or misplaced before acp.')
        require_notice(settings)
        verify_binary(args[0])
        self.logical_id, self.folder = session_id, Path(folder)
        self.receipt_dir = self.folder / NAMESPACE / session_id
        self.receipt_dir.mkdir(parents=True, exist_ok=True)
        self.audit = self.receipt_dir / 'handoff.jsonl'
        self.native_log = self.receipt_dir / 'native.jsonl'
        self.native_id = provider_id(session_log(session_id, folder=folder))
        self.args, self.env, self.cwd, self.roots = args, dict(env), Path(cwd), tuple(roots)
        self.policy = policy
        self._closed, self._ready = False, False
        self.on_event = None
        self.session_id, self.model, self.tools = None, None, []
        self.effort, self.model_note = None, None
        self.sent, self.replayed, self.denied, self.tool_calls, self.tasks = [], [], [], set(), {}
        self.steps, self.exit_code = 0, None
        self._events, self._state_lock = queue.Queue(), threading.RLock()
        self._work = codex_session._read_work(self.receipt_dir / 'work.json')
        self._pending_long = set(self._work.get('pending', {}))
        self._calls, self._completed = {}, set()
        self._text, self._usage, self._echo, self._sent_text = '', None, '', ''
        self._worker = None
        self._fatal = None
        self.reading_only = False       # a turn that only takes in manuals: every tool call is refused
        self._loading = True
        self._rules = Path(prompt_file).read_text(encoding='utf-8-sig') if prompt_file else ''
        self._rules += ('\n' + stage_files.GUIDANCE + '\nUse letitedit tools for editing. Shell execution is refused. Read installed skills through '
                        'letitedit_skill. Collect every Still working response with letitedit_wait(call_id). '
                        'Do not repeat a completed edit. Never change billing settings.\n')
        self._record_launch(args)
        profile = ai_clis.profile('antigravity', settings).resolve()
        self._private_profile = profile
        if profile == Path.home() / '.gemini' or profile.is_relative_to(Path.home() / '.gemini'):
            raise ValueError('Headless Antigravity requires its private Gemini home.')
        profile.mkdir(parents=True, exist_ok=True)
        self.env['GEMINI_HOME'] = str(profile)
        temp = Path(tempfile.mkdtemp(prefix='letitedit-agy-'))
        self.env.update({'TEMP': str(temp), 'TMP': str(temp)})
        self.connector = None
        try:
            self.connector = acp_client.Connector(args[0], cwd, self.env, self._update, self._permission,
                                                  temp=temp, args=args[1:], spawn=spawn)
            self.proc, self.pid = self.connector.process, self.connector.process.pid
            info = self.connector.initialize().get('agentInfo') or {}
            if info.get('name') != 'Antigravity ACP Server' or info.get('version') != VERSION:
                raise UnsupportedCLI(f'Google ACP identity/version differs from pinned agy {VERSION}: {info}')
            try:
                self.connector.request('authenticate', {'methodId': 'oauth-personal'}, timeout=45)
            except (acp_client.AcpError, TimeoutError) as error:
                raise ValueError('Antigravity needs you to sign in again in Connect Your AI.') from error
            servers = json.loads(Path(mcp_config).read_text(encoding='utf-8-sig')) if mcp_config else []
            base = {'cwd': str(Path(cwd).resolve()), 'mcpServers': servers,
                    '_meta': {'antigravity': {'disabledTools': ['run_workflow', 'invoke_subagent'],
                                             'systemPrompt': {'append': self._rules}}}}
            if resume:
                if not self.native_id:
                    raise ValueError('No native Antigravity session receipt; cannot safely resume this stage.')
                reply = None
                for method, allowed in zip(('session/resume', 'session/load'), self.connector.can_resume()):
                    if not allowed:
                        continue
                    try:
                        reply = self.connector.request(method, dict(base, sessionId=self.native_id), timeout=120)
                        break
                    except acp_client.AcpError as error:
                        if error.error.get('code') != -32601:
                            raise
                if reply is None:
                    raise ValueError('Google ACP cannot resume this stage; no replacement conversation was created.')
            else:
                if self.native_id:
                    raise ValueError('A native Antigravity session already exists; resume it instead.')
                reply = self.connector.request('session/new', base, timeout=120)
                self.native_id = reply.get('sessionId')
                if not self.native_id:
                    raise ValueError('Google ACP did not return a session ID.')
                self._native({'type': 'session', 'sessionId': self.native_id})
            if reply.get('sessionId', self.native_id) != self.native_id:
                raise ValueError('Google ACP resumed a different session.')
            # A per-session choice, never the account's default silently: the model and thinking asked for, or the
            # nearest this account offers today (Google renames its models), said in one line in the run's log (T437).
            picked = acp_client.choose(self.connector, self.native_id, reply, model, effort,
                                       labels=ai_clis.choice_labels('antigravity'), account='this Google account', what='this run')
            self.model, self.effort, self.model_note = picked['model'], picked['effort'], picked['note']
            self.connector.request('session/set_config_option',
                {'sessionId': self.native_id, 'configId': 'mode', 'value': 'default'}, timeout=60)
            self._loading = False
            if self.model_note:
                self._emit({'type': 'system', 'subtype': 'letitedit_note', 'text': self.model_note})
            self._emit({'type': 'system', 'subtype': 'init', 'session_id': session_id, 'model': self.model})
        except BaseException:
            self.close()
            if not self.connector:
                acp_client.remove_temp(temp)
            raise

    def _native(self, row):
        with self._state_lock, open(self.native_log, 'a', encoding='utf-8') as stream:
            stream.write(json.dumps({'at': time.time(), 'model': self.model, **row}, ensure_ascii=False) + '\n')

    def _save_work(self):
        codex_session._write_work(self.receipt_dir / 'work.json', self._work)

    def _permission(self, params):
        allow, why = (False, READING_ONLY) if self.reading_only else decide(
            params.get('toolCall') or {}, self.roots,
            protected=(self.receipt_dir, self.folder / 'plan_rough', self.folder / 'fine_finish',
                       self.folder / 'review_export'), private=(self._private_profile,), cwd=self.cwd, policy=self.policy)
        if not allow:
            self.denied.append((tool_name(params.get('toolCall') or {}), why))
        want = 'allow_once' if allow else 'reject_once'
        self._native({'type': 'permission', 'toolCall': params.get('toolCall'), 'decision': want, 'reason': why})
        return next((o['optionId'] for o in params.get('options', []) if o.get('kind') == want), None)

    def _update(self, params):
        try:
            self._receive_update(params)
        except (OSError, ValueError, TypeError) as error:
            # A broken ledger must end the turn, never kill the JSON-RPC reader and leave prompt waiting a day.
            self._fatal = 'Antigravity could not record its tool state: ' + str(error)[:500]
            self._events.put(({'type': 'result', 'subtype': 'error', 'is_error': True,
                               'result': self._fatal}, False))

    def _receive_update(self, params):
        with self._state_lock:
            self._native({'type': 'update', **params})
            if self._loading or params.get('sessionId') != self.native_id:
                return  # loadSession history must not become a new tool exchange or a delivery receipt
            row = params.get('update') or {}
            kind = row.get('sessionUpdate')
            if kind == 'agent_message_chunk':
                self._text += (row.get('content') or {}).get('text', '')
            elif kind == 'user_message_chunk':
                self._echo += (row.get('content') or {}).get('text', '')
                if self._echo == self._sent_text:
                    self._delivered('echo')
            elif kind == 'usage_update':
                self._usage = row.get('usage') or row
            elif kind in ('tool_call', 'tool_call_update'):
                ident = row.get('toolCallId')
                if not ident or ident in self._completed:
                    return
                merged = self._calls.setdefault(ident, {})
                for key, value in row.items():
                    if key == '_meta':
                        merged[key] = {**merged.get(key, {}), **value}
                    else:
                        merged[key] = value
                name, inputs = tool_name(merged), tool_input(merged)
                if ident not in self.tool_calls:
                    self._record_work('inflight', ident, {'tool': name, 'arguments': inputs})
                    self._emit({'type': 'assistant', 'message': {'content': [
                        {'type': 'tool_use', 'id': ident, 'name': name, 'input': inputs}]}})
                else:
                    call = self._work['inflight'][ident]
                    if call_records.identity(call['tool'], call['arguments']) != call_records.identity(name, inputs):
                        call_records.update_exchange(self.receipt_dir, call['server_call'], name, inputs)
                    self._work['inflight'][ident].update(tool=name, arguments=inputs)
                if merged.get('status') in ('completed', 'failed'):
                    self._finish_tool(ident, merged)
                    self._completed.add(ident)
                self._save_work()

    def _finish_tool(self, ident, row):
        name, inputs = tool_name(row), tool_input(row)
        content = [b.get('content', b) for b in row.get('content') or [] if isinstance(b, dict)]
        result = row.get('rawOutput') if row.get('rawOutput') is not None else {'content': content}
        result = _result_value(result)
        text = _result_text(result)
        failed = row.get('status') == 'failed' or _result_failed(result)
        pending = re.search(r'call_id=["\']([^"\']+)', text) if text.startswith('Still working') else None
        records = list(codex_session._job_records(result))
        states = [r['state'] for r in records if 'state' in r]
        call = {'tool': name, 'arguments': inputs}
        if 'server_call' in self._work['inflight'].get(ident, {}):
            call['server_call'] = self._work['inflight'][ident]['server_call']
            call_records.update_exchange(self.receipt_dir, call['server_call'], name, inputs, seen=True)
        status_call = bool(inputs.get('job_id')) or name.split('__')[-1] == 'letitedit_wait'
        running = status_call and any(s not in ('done', 'failed', 'error', 'cancelled', 'interrupted') for s in states)
        ids = {r['job_id'] for r in records if r.get('job_id')}
        if not failed and len(ids) == 1:
            call['job_id'] = ids.pop()
        if pending:
            self._pending_long.add(pending[1])
            self._record_work('pending', pending[1], call)
        elif not failed and not running:
            self._collect_seen(name, inputs, ident)
        if running:
            self._work['inflight'][ident] = call
        else:
            self._work['inflight'].pop(ident, None)
            if not failed and not pending and not status_call and call.get('job_id'):
                self._work.setdefault('collected', []).append({'bucket': 'inflight', 'id': ident, **call,
                    'result_record': {'file': str(self.audit), 'tool_use_id': ident},
                    'receipt': {'by': 'ai', 'seen_by_ai': True, 'at': time.time()}})
        self._emit({'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': ident,
                    'content': json.dumps(result), 'is_error': bool(failed)}]}})

    def _delivered(self, via):
        if self._sent_text and (not self.replayed or self.replayed[-1][1] != self._sent_text):
            self._native({'type': 'delivered', 'text': self._sent_text, 'via': via})
            self._emit({'type': 'user', 'message': {'content': [{'type': 'text', 'text': self._sent_text}]}})

    def send(self, text, images=()):
        antigravity_budget.check_text(text)
        if self._closed or self._fatal or self._worker and self._worker.is_alive():
            return None
        self._sent_text, self._echo, self._text, self._usage = text, '', '', None
        digest = hashlib.sha256(text.encode('utf-8')).hexdigest()
        self._native({'type': 'prompt_sent', 'sha256': digest, 'bytes': len(text.encode('utf-8'))})
        self.sent.append(digest)
        def ask():
            error, answer, provider_error = None, {}, None
            try:
                answer = self.connector.request('session/prompt', {'sessionId': self.native_id,
                    'prompt': [{'type': 'text', 'text': text}, *[acp_client.image_block(p) for p in images]]}, timeout=86400)
                with self._state_lock:
                    self._delivered('prompt_response')
                answer = self._collect_before_end(answer)
            except Exception as exc:  # protocol failure is a terminal runner event
                error = str(exc)
                if isinstance(exc, acp_client.AcpError):
                    provider_error = exc.error
            with self._state_lock:
                error = self._fatal or error
                usage = answer.get('usage') or self._usage
                self._native({'type': 'turn', 'answer': answer, 'usage': usage, 'error': error})
                # Only this prompt's typed provider failure may classify allowance/sign-in.
                # Assistant content and process stderr (including earlier turns) are not provider errors.
                said = json.dumps(provider_error) if provider_error else ''
                failure = None
                if ai_antigravity.QUOTA.search(said):
                    failure = {'kind': 'limit', 'words': 'Google says this account has reached its Antigravity allowance. Try again after it resets.'}
                elif ai_antigravity.SIGNED_OUT.search(said) or re.search(r'\bUNAUTHENTICATED\b', said, re.I):
                    failure = {'kind': 'signin', 'words': 'Antigravity needs you to sign in again through Connect Your AI.'}
                elif answer.get('stopReason') not in (None, 'end_turn'):
                    error = 'Antigravity stopped this turn: ' + str(answer['stopReason'])
                if failure:
                    error = failure['words']
                    if failure['kind'] == 'signin':
                        self._emit({'type': 'assistant', 'error': 'authentication_failed',
                                    'message': {'content': [{'type': 'text', 'text': error}]}})
                    elif failure['kind'] == 'limit':
                        error = 'Usage limit reached. ' + error
                work = unresolved(self.folder, self.logical_id)
                # Runner-read receipts are acknowledged only after this successful recovery turn. They
                # cannot themselves mark the provider's turn failed and prevent that acknowledgement.
                pending = bool(work.get('inflight') or work.get('pending') or work.get('unreadable'))
                self._emit({'type': 'result', 'subtype': 'error' if error else 'uncollected_work' if pending else 'success',
                            'result': error or self._text, 'is_error': bool(error or pending), 'usage': usage})
        self._worker = threading.Thread(target=ask, name='antigravity-turn', daemon=True)
        self._worker.start()
        return digest

    def _collect_before_end(self, answer):
        """agy ends a turn whenever the model stops, even while a call it made still answers "Still working". The next
        turn starts agy again, which restarts the tool server and ends that call, so nothing could collect it. While
        this server still runs such calls, ask (at most COLLECT_ASKS times) for letitedit_wait in the same session.
        Each ask is its own message with its own receipts; any failure goes on to the usual turn result."""
        for _ in range(COLLECT_ASKS):
            with self._state_lock:
                waiting = {i: c for i, c in self._work.get('pending', {}).items()
                           if not (c.get('job_id') or (c.get('arguments') or {}).get('job_id'))
                           and not str(i).endswith(':uncollected')}       # a job's status outlives the server
            if not waiting or self._fatal or answer.get('stopReason') != 'end_turn' or not self.alive():
                break
            text = ('Before this turn ends: ' + ', '.join(f'{i} ({c.get("tool", "").split("__")[-1]})'
                                                          for i, c in sorted(waiting.items())) +
                    ' answered "Still working" and the tool server is still running it. Collect each now with '
                    'letitedit_wait(call_id) and use its result; do not start it again. Then end your turn.')
            with self._state_lock:
                self._native({'type': 'turn', 'answer': answer, 'usage': answer.get('usage') or self._usage,
                              'error': None})
                self._sent_text, self._echo = text, ''
                self._native({'type': 'prompt_sent', 'sha256': hashlib.sha256(text.encode('utf-8')).hexdigest(),
                              'bytes': len(text.encode('utf-8')), 'why': 'collect_still_working'})
            answer = self.connector.request('session/prompt', {'sessionId': self.native_id,
                                                               'prompt': [{'type': 'text', 'text': text}]}, timeout=86400)
            with self._state_lock:
                self._delivered('prompt_response')
        return answer

    def holding(self):
        return False  # an ended ACP prompt always hands unresolved work to T404; no idle-based completion

    def wait_echo(self, seen, timeout_s, **kwargs):
        return claude_session.ClaudeSession.wait_echo(self, seen, timeout_s, **kwargs)

    def alive(self):
        return not self._closed and not self.connector.closed.is_set() and self.proc.poll() is None

    def stopped(self):
        return bool(self._fatal) or not self.alive()

    def reconcile(self, job_result):
        with self._state_lock:
            value = reconcile(self.folder, self.logical_id, job_result)
            self._work = codex_session._read_work(self.receipt_dir / 'work.json')
            self._pending_long = set(self._work.get('pending', {}))
            return value

    def acknowledge_recovery(self, supplied):
        with self._state_lock:
            codex_session.acknowledge_recovery(self.folder, self.logical_id, supplied, namespace=NAMESPACE)
            self._work = codex_session._read_work(self.receipt_dir / 'work.json')

    def turn(self, limit_s, **kwargs):
        result = claude_session.ClaudeSession.turn(self, limit_s, **kwargs)
        if self._worker and result['ended'] == 'result':
            self._worker.join(timeout=5)
        return result

    def close(self, wait_s=None):
        if self._closed:
            return self.exit_code
        self._closed = True
        if self.connector:
            try:
                if self.native_id:
                    self.connector.notify('session/cancel', {'sessionId': self.native_id})
            except acp_client.Gone:
                pass
            self.connector.end()
            if self._worker:
                self._worker.join(timeout=5)
            for stream in (self.proc.stdout, getattr(self.proc, 'stderr', None)):    # a desktop process has no stderr pipe
                if stream:
                    stream.close()
            self.exit_code = self.proc.poll()
        return self.exit_code


def ask_once(prompt, *, images=(), model=None, effort=None, settings=None, timeout=600):
    """One read-only auxiliary turn for a critic or title helper, through the same guarded transport.

    Returns subprocess.CompletedProcess with a JSON result/usage envelope, as the existing Claude helper does.
    Does not use or resolve the person's everyday agy executable.
    """
    require_activation()
    settings = ai_clis.chat_settings() if settings is None else settings
    require_notice(settings)
    exe = ensure_cli(settings)
    with tempfile.TemporaryDirectory(prefix='letitedit-agy-once-') as folder:
        cwd = Path(folder) / 'workspace'
        cwd.mkdir()
        picked = ai_clis.choice('antigravity', 'plan', settings, pin={'model': model, 'effort': effort})
        session = AntigravitySession(command(exe, 'once', cwd=cwd, settings=settings), session_env(), cwd,
            session_id='once', folder=folder, roots=(), settings=settings,
            model=picked['model'], effort=picked['effort'])
        try:
            session.send(prompt, images=images)
            result = session.turn(timeout, every_s=.2)
            failed = result.get('is_error') or result['ended'] != 'result'
            run = subprocess.CompletedProcess(['agy', 'acp'], int(bool(failed)),
                stdout=json.dumps({'result': result.get('text', ''), 'usage': result.get('usage')}),
                stderr=result.get('text', '') if failed else '')
            run.model, run.effort, run.model_note = session.model, session.effort, session.model_note
            return run
        finally:
            session.close()
