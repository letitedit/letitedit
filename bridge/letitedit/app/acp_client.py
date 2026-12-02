"""A small client for the Agent Client Protocol, the way letitedit reaches a connector AI (ai_list.json, protocol "acp").

Newline-delimited JSON-RPC over the connector's stdin and stdout. It says who it is (clientInfo.name = "letitedit"), and
never reads a sign-in file or sends a made-up identity. Nothing here names any one AI: an AI's quirks live in its adapter
(Adapter below is the default; ai_antigravity.py is Google's).

Each start gets its own temp folder, emptied when it ends, because a connector can unpack a lot there. The whole process tree
ends with this process, even if this process is killed (a Windows job object).
"""
import base64
import ctypes
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

import letitedit.core.quiet_subprocess as quiet_subprocess  # noqa: F401  (T52: no console windows, so nothing takes the keyboard focus)
from letitedit.core import host  # noqa: E402

CLIENT_NAME = 'letitedit'
PROTOCOL_VERSION = 1
SECRET = re.compile(r'(token|secret|password|authorization|cookie)', re.I)
QUERY = re.compile(r'(https?://[^\s"\'<>?]+)\?[^\s"\'<>]*')


class AcpError(RuntimeError):
    """The connector answered a request with an error."""

    def __init__(self, method, error):
        self.method, self.error = method, error if isinstance(error, dict) else {'message': str(error)}
        super().__init__(f"{method}: {self.error.get('message', error)}")


class Gone(RuntimeError):
    """The connector's process ended."""


def _kill_on_close_job():
    """A job object that ends everything in it when this process goes, however it goes. None when it can't be made."""
    if os.name != 'nt':
        return None

    class Basic(ctypes.Structure):
        _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64), ('PerJobUserTimeLimit', ctypes.c_int64),
                    ('LimitFlags', wintypes.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
                    ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                    ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD), ('SchedulingClass', wintypes.DWORD)]

    class Io(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in ('r', 'w', 'o', 'rb', 'wb', 'ob')]

    class Extended(ctypes.Structure):
        _fields_ = [('Basic', Basic), ('Io', Io), ('ProcessMemoryLimit', ctypes.c_size_t), ('JobMemoryLimit', ctypes.c_size_t),
                    ('PeakProcessMemoryUsed', ctypes.c_size_t), ('PeakJobMemoryUsed', ctypes.c_size_t)]
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = k32.CreateJobObjectW(None, None)
    if not job:
        return None
    info = Extended()
    info.Basic.LimitFlags = 0x2000      # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):   # JobObjectExtendedLimitInformation
        return None
    return k32, job


class Adapter:
    """What differs between one connector AI and the next. This default fits a program that follows the protocol plainly."""

    def __init__(self, entry, settings=None):
        self.entry, self.settings = entry, settings or {}

    # --- starting it
    def env(self, base, profile, temp):
        """The connector's environment. `base` is a copy of this process's."""
        base.update({'TEMP': str(temp), 'TMP': str(temp), 'PYTHONUNBUFFERED': '1'})
        if self.entry.get('home_var'):
            base[self.entry['home_var']] = str(profile)
        return base

    def validate_initialize(self, reply):
        """Words saying what's wrong with the connector's answer to initialize, or None."""
        return None

    def session_meta(self, rules, disabled=()):
        """The connector's own extras for session/new and session/resume. None means the rules go in the first prompt."""
        return None

    def install_skills(self, profile):
        """Puts the letitedit skills where this AI reads them. Returns the folder or None."""
        return None

    # --- reading it
    def picture_from(self, update):
        """(path, base64 data) of a picture a tool call made, from the call's own record: the path in rawOutput, or the bytes
        inline. Never the agent's words."""
        raw = update.get('rawOutput')
        path = raw.get('imagePath') if isinstance(raw, dict) else None
        data = None
        for block in update.get('content') or []:
            inner = block.get('content') if isinstance(block, dict) else None
            if isinstance(inner, dict) and inner.get('type') == 'image' and inner.get('data'):
                data = inner['data']
        return path, data

    def tool_name(self, update):
        """What a tool call is called: letitedit's tools as the panel knows them, others by their title."""
        meta = (update.get('_meta') or {}).get('mcp') or {}
        if meta.get('tool'):
            return f"mcp__{meta.get('server', 'tool')}__{meta['tool']}"
        return str(update.get('title') or update.get('kind') or 'a step')

    def tool_input(self, update):
        raw = update.get('rawInput')
        if isinstance(raw, dict) and isinstance(raw.get('arguments'), dict):
            return raw['arguments']
        return raw if isinstance(raw, dict) else {}

    def turn_failure(self, text, stop_reason, stderr):
        """A turn that "finished" but failed: None, or {'kind': 'limit'|'signin'|'failed', 'words': ...}. Connectors report
        some failures as a normal end of turn."""
        return None

    def image_limit(self, text, stderr):
        """Words when a turn says the picture allowance has run out, while chat still works; else None."""
        return None

    def signin_refused(self, error):
        """A sign-in refused: {'state', 'message', ...} in words for a person."""
        return {'state': 'failed', 'message': str(error.get('message') or error)}


class Connector:
    """One running connector process."""

    def __init__(self, exe, cwd, env, on_update=None, on_permission=None, log_path=None, temp=None, *, args=(), spawn=None):
        self.on_update, self.on_permission = on_update, on_permission
        self.temp = Path(temp) if temp else None
        self.log = open(log_path, 'a', encoding='utf-8') if log_path else None
        self.stderr = []
        self.reply = None
        self._next, self._pending, self._lock = 1, {}, threading.Lock()
        self.closed = threading.Event()
        command = [sys.executable, exe] if str(exe).lower().endswith('.py') else [str(exe)]
        command += list(args)
        self._job = _kill_on_close_job()
        os.makedirs(cwd, exist_ok=True)
        self.process = spawn(command, env, str(cwd)) if spawn else subprocess.Popen(
            command, cwd=str(cwd), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if self._job:
            self._job[0].AssignProcessToJobObject(self._job[1], int(self.process._handle))
        elif not host.WINDOWS:
            host.watch_child(self.process.pid)
        threading.Thread(target=self._read_out, daemon=True).start()
        threading.Thread(target=self._read_err, daemon=True).start()

    def _note(self, kind, text):
        if self.log:
            try:
                self.log.write(f'{time.strftime("%H:%M:%S")} {kind} {QUERY.sub(r"\1?...", str(text))[:2000]}\n')
                self.log.flush()
            except (OSError, ValueError):
                pass

    def _read_out(self):
        for raw in iter(self.process.stdout.readline, b''):
            line = raw.decode('utf-8', 'replace').strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
                if not isinstance(msg, dict):
                    raise ValueError
            except ValueError:
                self._note('stray', line)
                continue
            self._dispatch(msg)
        self.closed.set()
        with self._lock:
            pending = list(self._pending.values())
        for box in pending:
            box.put(None)

    def _read_err(self):
        for raw in iter(self.process.stderr.readline, b''):
            line = raw.decode('utf-8', 'replace').rstrip()
            self.stderr = (self.stderr + [line])[-300:]
            self._note('err', line)

    def _dispatch(self, msg):
        if 'method' in msg and 'id' in msg:
            threading.Thread(target=self._their_request, args=(msg,), daemon=True).start()
        elif 'method' in msg:
            if msg['method'] == 'session/update' and self.on_update:
                self.on_update(msg.get('params') or {})
        elif 'id' in msg:
            box = self._pending.get(msg['id'])
            if box:
                box.put(msg)

    def _their_request(self, msg):
        if msg['method'] == 'session/request_permission':
            params = msg.get('params') or {}
            choice = self.on_permission(params) if self.on_permission else None
            outcome = {'outcome': 'selected', 'optionId': choice} if choice else {'outcome': 'cancelled'}
            self._send({'jsonrpc': '2.0', 'id': msg['id'], 'result': {'outcome': outcome}})
        else:       # files and terminals: initialize says we offer neither
            self._send({'jsonrpc': '2.0', 'id': msg['id'], 'error': {'code': -32601, 'message': 'not supported by letitedit'}})

    def _send(self, obj):
        data = (json.dumps(obj) + '\n').encode('utf-8')
        with self._lock:
            try:
                self.process.stdin.write(data)
                self.process.stdin.flush()
            except (OSError, ValueError) as exc:
                raise Gone(str(exc)) from exc

    def request(self, method, params=None, timeout=120):
        with self._lock:
            rid, self._next = self._next, self._next + 1
            box = queue.Queue()
            self._pending[rid] = box
        self._send({'jsonrpc': '2.0', 'id': rid, 'method': method, 'params': params or {}})
        try:
            msg = box.get(timeout=timeout)
        except queue.Empty:
            raise TimeoutError(f'{method}: no answer in {timeout} s') from None
        finally:
            self._pending.pop(rid, None)
        if msg is None:
            raise Gone(f'the connector ended during {method}')
        if 'error' in msg:
            raise AcpError(method, msg['error'])
        return msg.get('result') or {}

    def notify(self, method, params=None):
        self._send({'jsonrpc': '2.0', 'method': method, 'params': params or {}})

    # --- the protocol's steps
    def initialize(self, version='1'):
        self.reply = self.request('initialize', {
            'protocolVersion': PROTOCOL_VERSION,
            'clientCapabilities': {'fs': {'readTextFile': False, 'writeTextFile': False}, 'terminal': False},
            'clientInfo': {'name': CLIENT_NAME, 'title': 'letitedit', 'version': version}}, timeout=180)
        return self.reply

    def can_resume(self):
        caps = (self.reply or {}).get('agentCapabilities') or {}
        return 'resume' in (caps.get('sessionCapabilities') or {}), bool(caps.get('loadSession'))

    def end(self):
        """Ends the whole tree and empties this start's temp folder."""
        try:
            self.process.stdin.close()
        except (OSError, ValueError):
            pass
        if self.process.poll() is None:
            if host.WINDOWS:
                subprocess.run(['taskkill', '/F', '/T', '/PID', str(self.process.pid)], capture_output=True)
            else:
                host.kill_tree(self.process.pid)
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
        if self.log:
            self.log.close()
            self.log = None
        if self.temp:
            remove_temp(self.temp)


def remove_temp(folder):
    """Empties a connector's temp folder; a file still in use stays until the next start's clean-up."""
    shutil.rmtree(folder, ignore_errors=True)


def clean_old_temps(root):
    """Temp folders of starts whose process is gone (a window closed in the middle, a power cut)."""
    root = Path(root)
    if not root.is_dir():
        return
    for folder in root.iterdir():
        pid = folder.name.split('-')[0]
        if not (folder.is_dir() and pid.isdigit()):
            continue
        if not host.WINDOWS:
            if host.process_stamp(pid) is None:
                remove_temp(folder)
            continue
        run = subprocess.run(['tasklist', '/FI', f'PID eq {pid}', '/NH'], capture_output=True, text=True, errors='replace')
        if pid not in (run.stdout or ''):
            remove_temp(folder)


def image_block(path):
    """A picture as a prompt block."""
    data = Path(path).read_bytes()
    kind = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp'}.get(Path(path).suffix.lower(), 'image/png')
    return {'type': 'image', 'mimeType': kind, 'data': base64.b64encode(data).decode('ascii')}


# --- the model and thinking a session offers, T437
# A connector's own list is the truth: its accounts and plans change, and a model it no longer offers must not stop a run.
EFFORT_IDS = ('thought_level', 'thinking_level')
EFFORT_ORDER = ('minimal', 'low', 'medium', 'high', 'xhigh', 'max')


def _choice_id(value):
    return value if isinstance(value, str) and value.strip() else None


def config_option(session, config_id):
    """A session's config option: 'model', or 'effort' (thought_level or thinking_level, whichever this connector has)."""
    options = (session or {}).get('configOptions')
    rows = [o for o in options if isinstance(o, dict) and _choice_id(o.get('id'))] if isinstance(options, list) else []
    if config_id == 'effort':
        return next((o for o in rows if o.get('id') in EFFORT_IDS), None) or \
            next((o for o in rows if o.get('category') == 'thought_level'), None)
    return next((o for o in rows if o.get('id') == config_id), None) or \
        next((o for o in rows if o.get('category') == config_id), None)


def _choice_rows(options, id_key):
    rows = []
    if isinstance(options, list):
        for option in options:
            if not isinstance(option, dict):
                continue
            value = _choice_id(option.get(id_key))
            if value:
                rows.append({'value': value, 'label': _choice_id(option.get('name')) or value})
            elif id_key == 'value' and 'group' in option:
                rows.extend(_choice_rows(option.get('options'), id_key))
    return rows


def option_rows(option):
    """[{'value', 'label'}] an option offers, including the choices inside its groups."""
    return _choice_rows((option or {}).get('options'), 'value')


def _legacy_models(session):
    models = (session or {}).get('models')
    return models if isinstance(models, dict) else {}


def _legacy_model_rows(session):
    return _choice_rows(_legacy_models(session).get('availableModels'), 'modelId')


def model_rows(session):
    """The current model menu, with ACP's older list as a fallback."""
    return option_rows(config_option(session, 'model')) or _legacy_model_rows(session)


def _model_config(session):
    option = config_option(session, 'model')
    current = _choice_id((option or {}).get('currentValue'))
    legacy_current = _choice_id(_legacy_models(session).get('currentModelId'))
    if option_rows(option) or not _legacy_model_rows(session):
        return option, current or legacy_current
    return None, legacy_current or current


def _family(model):
    """'gemini-3.8-flash' -> 'gemini', 'claude-opus-5-5' -> 'claude-opus': the words before the first with a digit."""
    words = []
    for word in str(model).lower().split('-'):
        if any(c.isdigit() for c in word):
            break
        words.append(word)
    return '-'.join(words) or str(model).lower()


def split_effort(model):
    """'gemini-4-neon-medium' -> ('gemini-4-neon', 'medium'): a model listed with its thinking in its id."""
    base, _, last = str(model or '').rpartition('-')
    return (base, last) if base and last in EFFORT_ORDER else (model, None)


def closest_effort(wanted, offered):
    """The offered thinking nearest the wanted one (a tie goes to the lighter); None when it can't be placed."""
    if not wanted or not offered or wanted in offered:
        return wanted
    ranked = [e for e in offered if e in EFFORT_ORDER]
    if wanted not in EFFORT_ORDER or not ranked:
        return None
    at = EFFORT_ORDER.index(wanted)
    return min(ranked, key=lambda e: (abs(EFFORT_ORDER.index(e) - at), EFFORT_ORDER.index(e)))


def closest_model(wanted, effort, session, *, refused=()):
    """Return the model to use, the requested effort, and whether the model matches."""
    option, current = _model_config(session)
    offered = [r['value'] for r in model_rows(session) if r['value'] not in refused]
    base, embedded = split_effort(wanted)
    level = embedded or effort
    if not wanted:
        return current, level, True
    if not offered:
        if option and not refused:
            return (base if config_option(session, 'effort') else wanted), level, True
        return current, level, split_effort(current)[0] == base
    if wanted in offered and embedded:
        return wanted, level, True
    variant = f'{base}-{level}'
    if level and variant in offered:
        return variant, level, True
    if base in offered:
        return base, level, True

    variants = [m for m in offered if split_effort(m)[0] == base]
    if variants:
        # A combined model ID can name a thinking level that's no longer offered for this model.
        levels = {split_effort(m)[1]: m for m in variants}
        thinking = closest_effort(level or split_effort(current)[1], list(levels))
        if thinking is None and split_effort(current)[0] == base:
            return current, level, True
        return levels.get(thinking, variants[0]), level, True

    # Some connectors return both a model menu and the effort-bearing IDs for each model.
    # Use the latter to check what a candidate can do without changing the session to probe it.
    available = {}
    for row in _legacy_model_rows(session):
        name, thinking = split_effort(row['value'])
        available.setdefault(name, set())
        if thinking:
            available[name].add(thinking)
    current_levels = {r['value'] for r in option_rows(config_option(session, 'effort'))}
    if current in offered and current_levels:
        available[current] = current_levels

    def takes_level(model):
        name, thinking = split_effort(model)
        if thinking:
            return not level or thinking == level
        levels = available.get(name, current_levels or None)
        return not level or levels is None or level in levels

    default = current or offered[0]
    family = [m for m in offered if _family(split_effort(m)[0]) == _family(base)]
    family.sort(key=lambda m: m != default)
    # Keep the requested family at the requested effort. Otherwise use the connector default
    # at that effort if it exists, or the closest effort its own model offers.
    default_base, default_level = split_effort(default)
    default_variants = {split_effort(m)[1]: m for m in offered if split_effort(m)[0] == default_base}
    nearest = closest_effort(level or default_level, list(default_variants))
    pick = next((m for m in family if takes_level(m)), default_variants.get(nearest, default))
    return pick, level, False


def _option_refused(error):
    """Configuration errors may be stale choices. Authentication and transport failures still surface."""
    return error.error.get('code') in (-32601, -32602) or re.search(
        r'\b(?:unknown|unsupported|invalid|unavailable)\s+(?:model|config option|thought.level|thinking.level|effort)\b',
        str(error.error.get('message') or ''), re.I)


def choose(connector, session_id, session, model, effort, *, labels=None, account='this account', what='this session'):
    """Sets a session's model and thinking to what the account offers that is nearest the wanted ones, and never fails
    for that alone. Returns {'model', 'effort', 'note'}: note is one plain line when the wanted one isn't offered.
    labels: {value: label} for models and efforts the connector no longer names (the app's own list)."""
    labels = dict(labels or {})
    model_option, current = _model_config(session)
    offered = model_rows(session)
    names = {**labels, **{r['value']: r['label'] for r in offered}}
    refused = set()
    while True:
        picked, level, matched = closest_model(model, effort, session, refused=refused)
        if not picked or picked == current:
            break
        try:
            if model_option:
                reply = connector.request('session/set_config_option',
                                          {'sessionId': session_id, 'configId': model_option['id'], 'value': picked}, timeout=60)
            else:
                reply = connector.request('session/set_model', {'sessionId': session_id, 'modelId': picked}, timeout=60)
            if reply.get('configOptions') or reply.get('models'):
                session = reply  # model-specific thinking options can change
                selected = _model_config(session)[1]
                if selected and selected != picked:
                    picked, matched = selected, False
        except AcpError as error:
            if not _option_refused(error):
                raise
            if error.error.get('code') == -32601:  # This setter is unavailable for every ID.
                picked, matched = current, False
                break
            refused.add(picked)
            continue
        break
    effort_option = config_option(session, 'effort')
    efforts = {r['value']: r['label'] for r in option_rows(effort_option)}
    now = _choice_id((effort_option or {}).get('currentValue'))
    embedded = split_effort(picked)[1]
    level_now = embedded
    if effort_option and not embedded:
        level_now = closest_effort(level, list(efforts)) or now
    if effort_option and not embedded and level_now and level_now != now:
        try:
            reply = connector.request('session/set_config_option',
                                      {'sessionId': session_id, 'configId': effort_option['id'], 'value': level_now}, timeout=60)
            level_now = _choice_id((config_option(reply, 'effort') or {}).get('currentValue')) or level_now
        except AcpError as error:
            if not _option_refused(error):
                raise
            level_now = now

    def word(thinking):
        return str(labels.get(thinking) or efforts.get(thinking) or thinking).lower()

    note = None
    picked_name = names.get(picked, picked)
    if not picked:
        note = f"The connector didn't confirm a model, so {what} uses the connector's default."
    elif model and not matched:
        tail = f' at {word(level_now)} thinking' if level_now and not embedded else ''
        if model_option or offered:
            note = f"{names.get(model, model)} isn't on {account}, so {what} uses {picked_name}{tail}."
        else:
            note = f"Couldn't select {names.get(model, model)}, so {what} uses {picked_name}{tail}."
    elif level and level_now and level_now != level:
        note = f"{word(level)} thinking isn't offered for {picked_name}, so {what} uses {word(level_now)}."
        note = note[0].upper() + note[1:]
    return {'model': picked, 'effort': level_now, 'note': note}
