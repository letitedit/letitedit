"""What Connect Your AI shows for one AI, read from the AI's own program: whether it is installed, its version and
whether an update is out, whether it is signed in and on which plan, and the models it offers now.

    status(ai, settings=None, models=False, env=None) -> dict      (app_tools.py ai-status --ai <id> [--models])

No model runs and no allowance is spent. Claude Code answers its `initialize` handshake (version, plan, models and the
efforts each takes); Codex its app-server (account/read for the plan, model/list for its models, saved where the chat
reads Codex's list); a connector AI its sign-in file by name, the plan it was offered at its last start, and, with
models=True, one session/new with no prompt (about 15 s), saved where the chat reads its menus. Whether an update is
out: Codex's own record of its last check (CODEX_HOME/version.json), Claude Code's stable release on npm (looked up at
most once a day), and a connector AI's pinned version in letitedit.

Each answer is also saved as <chat folder>/ai-status/<ai>.json, where the editor reads Claude's models for the chat's
model menu. Nothing here reads a credentials file or keeps an e-mail address.
"""
from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from letitedit.core import host
import letitedit.app.ai_clis as ai_clis

NPM_TAGS = 'https://registry.npmjs.org/-/package/@anthropic-ai/claude-code/dist-tags'
LATEST_EVERY_S = 24 * 3600
PROBE_S = 30
# Codex's plan names as account/read gives them, in words.
CODEX_PLANS = {'free': 'ChatGPT Free', 'go': 'ChatGPT Go', 'plus': 'ChatGPT Plus', 'pro': 'ChatGPT Pro',
               'prolite': 'ChatGPT Pro Lite', 'team': 'ChatGPT Business', 'business': 'ChatGPT Business',
               'enterprise': 'ChatGPT Enterprise', 'edu': 'ChatGPT Edu'}


def chat_folder(env=None):
    """Where the chat keeps its own files: LETITEDIT_AI_STATUS_DIR (the editor names its own), the folder of
    LETITEDIT_CHAT_SETTINGS in a test window, else the per-person data folder."""
    env = os.environ if env is None else env
    if env.get('LETITEDIT_AI_STATUS_DIR'):
        return Path(env['LETITEDIT_AI_STATUS_DIR'])
    own = env.get('LETITEDIT_CHAT_SETTINGS')
    return Path(own).parent if own else host.local_data(env) / 'letitedit' / 'chat'


def status_path(ai, env=None):
    return chat_folder(env) / 'ai-status' / f'{ai}.json'


def version_key(text):
    """'2.1.336' -> (2, 1, 336); a pre-release keeps only its numbers before the dash."""
    numbers = re.findall(r'\d+', str(text or '').split('-')[0])
    return tuple(int(n) for n in numbers[:4])


def update_word(version, latest):
    """'available' when the latest release is newer than this one, else ''."""
    return 'available' if version and latest and version_key(latest) > version_key(version) else ''


def _previous(ai, env=None):
    try:
        return json.loads(status_path(ai, env).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {}


def _save(ai, answer, env=None):
    path = status_path(ai, env)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(answer, indent=1, ensure_ascii=False), encoding='utf-8')
        os.replace(temp, path)
    except OSError:
        pass


def _run(args, timeout=PROBE_S, env=None, cwd=None):
    try:
        return subprocess.run(args, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout,
                              env=env, cwd=cwd, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None


def _end(process):
    """Ends a program and anything it started (a .cmd shim's own program too)."""
    if process.poll() is not None:
        return
    if os.name == 'nt':
        subprocess.run(['taskkill', '/T', '/F', '/PID', str(process.pid)], capture_output=True, timeout=30)
    else:
        process.kill()
    try:
        process.wait(5)
    except subprocess.TimeoutExpired:
        pass


def _talk(args, first, answer, timeout=None, env=None):
    """Starts a program that speaks JSON lines on stdin and stdout, sends `first`, and passes each line it prints to
    answer(message, send) until answer returns True, for at most `timeout` seconds even when it never prints. The
    program is ended either way."""
    try:
        process = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                   encoding='utf-8', errors='replace', env=env, cwd=tempfile.gettempdir())
    except OSError:
        return False
    lines = queue.Queue()
    timeout = PROBE_S if timeout is None else timeout

    def read():
        for line in iter(process.stdout.readline, ''):
            lines.put(line)
        lines.put(None)

    threading.Thread(target=read, daemon=True).start()

    def send(message):
        process.stdin.write(json.dumps(message) + '\n')
        process.stdin.flush()

    done = False
    try:
        send(first)
        ends = time.monotonic() + timeout
        while not done:
            try:
                line = lines.get(timeout=max(0.0, ends - time.monotonic()))
            except queue.Empty:
                break
            if line is None:
                break
            try:
                message = json.loads(line)
            except ValueError:
                continue
            done = isinstance(message, dict) and bool(answer(message, send))
    except (OSError, ValueError):
        pass
    finally:
        try:
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(2)
        except subprocess.TimeoutExpired:
            _end(process)
    return done


# ---------------------------------------------------------------------------------------------------- Claude Code

def claude_latest(previous, fetch=None):
    """Claude Code's stable release (npm's "stable" tag), looked up at most once a day; '' when it can't be read."""
    if previous.get('latest') and time.time() - float(previous.get('latest_at') or 0) < LATEST_EVERY_S:
        return previous['latest'], previous['latest_at']
    if fetch is None:
        def fetch():
            request = urllib.request.Request(NPM_TAGS, headers={'User-Agent': 'letitedit'})
            with urllib.request.urlopen(request, timeout=5) as reply:   # noqa: S310 - a fixed https address
                return json.loads(reply.read().decode('utf-8'))
    try:
        latest = str(fetch().get('stable') or '')
    except Exception:  # noqa: BLE001 - offline, or the registry is down: no claim either way
        latest = ''
    return (latest, time.time()) if latest else (previous.get('latest', ''), previous.get('latest_at', 0))


def claude_plan(account):
    plan = str((account or {}).get('subscriptionType') or '').strip()
    if plan and not plan.lower().startswith('claude'):
        plan = 'Claude ' + plan[:1].upper() + plan[1:]
    return plan


def claude_signed_in(account):
    """True with a sign-in or the person's own API key, False when Claude Code says it has no sign-in, else None."""
    account = account or {}
    if account.get('email') or account.get('subscriptionType') or account.get('apiKeySource'):
        return True
    if account.get('tokenSource') == 'none':
        return False
    return None


def claude_models(rows):
    """Claude Code's own model menu: its main models (not the older ones it keeps under "more", not its own Default,
    which letitedit's Auto stands for), each with the efforts it takes."""
    out = []
    for row in rows or []:
        if not isinstance(row, dict) or row.get('overflow') or not row.get('value') or row.get('value') == 'default':
            continue
        out.append({'value': str(row['value']), 'label': str(row.get('displayName') or row['value']),
                    'tip': str(row.get('description') or ''),
                    'efforts': [str(e) for e in row.get('supportedEffortLevels') or []] if row.get('supportsEffort') else []})
    return out


def claude_status(exe, previous, env=None, fetch=None):
    found = {}

    def answer(message, send):
        if message.get('type') != 'control_response':
            return False
        found.update(((message.get('response') or {}).get('response')) or {})
        return True

    # only the handshake: none of the person's tool servers or hooks start for it
    _talk([exe, '-p', '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose', '--strict-mcp-config',
           '--mcp-config', '{"mcpServers":{}}', '--settings', '{"disableAllHooks":true}'],
          {'type': 'control_request', 'request_id': 'letitedit-status', 'request': {'subtype': 'initialize'}}, answer, env=env)
    version = str(found.get('claude_code_version') or '')
    if not version:
        run = _run([exe, '--version'], timeout=15, env=env)
        version = (re.search(r'\d+\.\d+\.\d+\S*', run.stdout or '') or [''])[0] if run else ''
    latest, latest_at = claude_latest(previous, fetch)
    account = found.get('account')
    # no handshake (an older program, say): its own status command, by its exit code
    signed = claude_signed_in(account) if account is not None else ai_clis.signed_in('claude', exe)
    return {'version': version, 'latest': latest, 'latest_at': latest_at, 'update': update_word(version, latest),
            'signed_in': signed, 'plan': claude_plan(account),
            'models': claude_models(found.get('models'))}


# ---------------------------------------------------------------------------------------------------- Codex

def codex_home(env=None):
    env = os.environ if env is None else env
    return Path(env.get('CODEX_HOME') or Path.home() / '.codex')


def codex_latest(env=None):
    """Codex's own record of its last update check."""
    try:
        return str(json.loads((codex_home(env) / 'version.json').read_text(encoding='utf-8-sig')).get('latest_version') or '')
    except (OSError, ValueError, AttributeError):
        return ''


def codex_plan(account):
    if not isinstance(account, dict):
        return ''
    if account.get('type') == 'apiKey':
        return 'API key'
    plan = str(account.get('planType') or '').strip()
    return CODEX_PLANS.get(plan.lower(), 'ChatGPT ' + plan[:1].upper() + plan[1:] if plan else '')


def codex_status(exe, env=None):
    """Codex's app-server: initialize, account/read, then model/list (saved as the chat's codex-models.json)."""
    found = {'models': []}

    def answer(message, send):
        ident = message.get('id')
        if ident == 1:
            send({'method': 'initialized'})
            send({'id': 2, 'method': 'account/read', 'params': {}})
        elif ident == 2:
            if isinstance(message.get('result'), dict):     # an error reply: `codex login status` decides below
                found['account'] = message['result']
            send({'id': 3, 'method': 'model/list', 'params': {'limit': 100}})
        elif ident == 3:
            result = message.get('result') or {}
            found['models'] += [m for m in result.get('data') or [] if isinstance(m, dict)]
            if result.get('nextCursor'):
                send({'id': 3, 'method': 'model/list', 'params': {'limit': 100, 'cursor': result['nextCursor']}})
                return False
            return True
        return False

    _talk([exe, 'app-server'], {'id': 1, 'method': 'initialize',
                                'params': {'clientInfo': {'name': 'letitedit-status', 'version': '1.0'},
                                           'capabilities': {'experimentalApi': True}}}, answer, env=env)
    run = _run([exe, '--version'], timeout=15, env=env)
    version = (re.search(r'\d+\.\d+\.\d+\S*', run.stdout or '') or [''])[0] if run else ''
    latest = codex_latest(env)
    reply = found.get('account')
    if reply is None:
        signed = ai_clis.signed_in('codex', exe)
    else:
        signed = bool(reply.get('account')) or (False if reply.get('requiresOpenaiAuth') else None)
    if found['models']:
        snapshot = {'home': str(codex_home(env).resolve()), 'fetched_at': time.time(), 'data': found['models']}
        try:
            chat_folder(env).mkdir(parents=True, exist_ok=True)
            temp = chat_folder(env) / 'codex-models.json.tmp'
            temp.write_text(json.dumps(snapshot), encoding='utf-8')
            os.replace(temp, chat_folder(env) / 'codex-models.json')     # the chat may be reading it right now
        except OSError:
            pass
    models = [{'value': str(m.get('model') or m.get('id')), 'label': str(m.get('displayName') or m.get('model') or m.get('id')),
               'tip': str(m.get('description') or '')}
              for m in found['models'] if not m.get('hidden') and (m.get('model') or m.get('id'))]
    return {'version': version, 'latest': latest, 'update': update_word(version, latest), 'signed_in': signed,
            'plan': codex_plan((reply or {}).get('account')), 'models': models}


# ---------------------------------------------------------------------------------------------------- a connector AI

def connector_status(ai, exe, settings, models=False):
    from letitedit.app import acp_host     # the connector's own host: only a connector needs it
    adapter = acp_host.adapter_for(ai, settings)
    pinned = str(getattr(sys.modules.get(type(adapter).__module__), 'VERSION', '') or '')   # the version letitedit expects
    version = ''
    try:
        note = Path(exe).parent / '.installed.json'
        version = str(json.loads(note.read_text(encoding='utf-8-sig')).get('version') or '')
    except (OSError, ValueError, AttributeError):
        pass
    signed = ai_clis.signed_in(ai, exe, settings=settings)
    choices_file = ai_clis.profile(ai, settings) / acp_host.CHOICES_FILE
    if models and signed:
        work = ai_clis.ai_home(ai, settings) / 'work'
        work.mkdir(parents=True, exist_ok=True)
        connector = None
        try:
            # as the chat starts it: the saved sign-in, never a browser page, then a session with no prompt
            _, connector = acp_host._start(ai, settings, work, browser='cmd /c exit 0')
            method = ai_clis.AIS[ai].get('auth_method')
            auth = connector.request('authenticate', {'methodId': method}, timeout=acp_host.AUTH_WAIT_S) if method else None
            session = connector.request('session/new', {'cwd': str(work), 'mcpServers': []}, timeout=120)
            acp_host.save_choices(ai, settings, session, auth)
        except Exception:  # noqa: BLE001 - the last list stands
            pass
        finally:
            if connector:
                connector.end()
    try:
        offered = json.loads(choices_file.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        offered = {}
    return {'version': version, 'latest': pinned, 'update': 'needed' if version and pinned and version != pinned else '',
            'signed_in': signed, 'plan': str(offered.get('plan') or ''),
            'models': [{'value': str(m.get('value')), 'label': str(m.get('label') or m.get('value')), 'tip': ''}
                       for m in offered.get('models') or [] if isinstance(m, dict) and m.get('value')]}


# ---------------------------------------------------------------------------------------------------- one AI

def status(ai, settings=None, models=False, env=None, fetch=None, program=None):
    """One AI's answer (see the module's docstring), saved for the editor. `program`: the copy the editor shows (it
    looks in places of its own), else ai_clis.find's. `fetch` stands in for npm in tests."""
    if ai not in ai_clis.AIS:
        raise LookupError(f'{ai} is not in the list of AIs.')
    settings = ai_clis.chat_settings() if settings is None else settings
    env = ai_clis.child_env(env)     # a separate run: nothing tells it that it sits inside another session
    previous = _previous(ai, env)
    exe = str(Path(program)) if program and Path(program).is_file() else ai_clis.find(ai, settings)
    answer = {'ai': ai, 'installed': bool(exe), 'program': str(exe or ''), 'version': '', 'latest': '', 'update': '',
              'signed_in': None, 'plan': '', 'models': []}
    if exe:
        protocol = ai_clis.AIS[ai].get('protocol')
        if protocol == 'claude':
            answer.update(claude_status(str(exe), previous, env=env, fetch=fetch))
        elif protocol == 'codex':
            answer.update(codex_status(str(exe), env=env))
        else:
            answer.update(connector_status(ai, exe, settings, models=models))
    if (not answer['models'] and previous.get('models') and previous.get('program') == answer['program']
            and answer['signed_in'] is not False):
        answer['models'] = previous['models']       # this time it couldn't say: the last list it gave stands
    answer['fetched_at'] = time.time()
    _save(ai, answer, env)
    return answer
