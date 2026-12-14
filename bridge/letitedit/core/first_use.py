r"""First use of a feature that needs a local model or a model environment: get what is missing.

    need(env=None, models=(), feature='')   before the feature runs: builds the environment (env_build.ensure) and
                                            downloads the models (model_fetch.ensure). settings.json 'model_downloads':
                                            'auto' (default) = do it now; 'ask' / 'never' = raise with the sizes and
                                            the command that gets them (EnvMissing / ModelMissing, RuntimeErrors).
    need_for_python(python, models=(), feature='')   the same, the environment named by its python.exe path
                                            (<envs>\<name>\Scripts\python.exe; any other path: models only)
    optional(models=(), env=None, feature='') -> True when present / got now; False when the setting says ask/never
                                            or the download failed (for features with a fallback)
    events()                                what this process fetched or built (newest last)
    fetching(kind, name)                    held while this process gets a model ('model', id) or builds an environment
                                            ('env', name): need() holds it, and so does the first video's background
                                            fetch (letitedit.core.first_video_models). A need() for the same one in
                                            another process waits for it (a line on the card, with the progress the background
                                            fetch writes to <root>\cache\first-video-models.json) instead of getting it
                                            again; an environment another process is building is waited for the same way.
                                            The lock is the operating system's (letitedit.core.fetch_lock), on a file
                                            beside what it guards (models\.fetching-<id>.lock, envs\.fetching-<name>.lock):
                                            a process that ends, however it ends, lets go of it by itself, and nothing
                                            ever runs without holding it.

Sizes are worked out before anything is downloaded and written, with each result, to <root>\cache\first-use.log
(one JSON line per event) and to stderr (stdout is the MCP channel). Once a model or environment is confirmed
present it is not checked again in this process. A missing manifest / recipe entry never stops a feature: the
feature then runs as before (and fails as before when the files really are missing).
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

from letitedit.core import paths as _paths  # noqa: E402  (the install folder and bridge\, wherever this file is)
from letitedit.core import host  # noqa: E402
ROOT = Path(os.path.normpath(os.environ.get('LETITEDIT_ROOT') or _paths.CODE_ROOT))
LOG = Path(os.environ.get('LETITEDIT_CACHE') or ROOT / 'cache') / 'first-use.log'
STATUS = LOG.parent / 'first-video-models.json'     # the background fetch's progress (first_video_models)
WAIT_S = 3 * 3600       # the longest a need() waits for another process's download or build
POLL_S = 2.0
_ok = set()
_lock = threading.RLock()
_notes = []
_events = []


def _say(text):
    try:
        sys.stderr.write(f'[letitedit first use] {text}\n')
        sys.stderr.flush()
    except Exception:  # noqa: BLE001
        pass


def _tell(feature, size_text):
    """Before a first-use download starts (T76): in plain words on the progress card of a video being made, and in the reply of the
    tool call it happens in (letitedit_mcp), since the line on stderr reaches nobody."""
    name = feature or 'A part of letitedit'
    text = f"{name[:1].upper()}{name[1:]}: downloading {size_text}, first time only"
    _notes.append(text)
    _card(text)
    return text


def _card(text):
    try:
        import letitedit.app.progress_feed as progress_feed
        progress_feed.note(text)
    except Exception:  # noqa: BLE001 - words on a card never stop the work
        pass


def say_in_reply(text):
    """Something the person should hear, in the reply of the tool call it happens in."""
    _notes.append(text)


def drain():
    """What was said since the last time, once."""
    said = list(_notes)
    _notes.clear()
    return said


def _log(ev):
    ev = dict(ev, at=time.strftime('%Y-%m-%d %H:%M:%S'))
    _events.append(ev)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, 'a', encoding='utf-8') as fh:
            fh.write(json.dumps(ev) + '\n')
    except OSError:
        pass


def events():
    return list(_events)


def _started(pid):
    """When the running process `pid` started, or None when it has exited or can't be read (a pid that now belongs to
    a protected process after a restart is not ours either)."""
    from letitedit.core import render_lock
    try:
        if render_lock.pid_state(pid) == 'gone':    # exited, even while a handle keeps its record (and start time)
            return None
        return render_lock.pid_started(pid)
    except Exception:  # noqa: BLE001 - unreadable: not a process of ours
        return None


def fetching(kind, name, on_wait=None):
    """Hold it while this process gets it (letitedit.core.fetch_lock.held: an operating-system lock, let go by itself
    when a process ends): another holder is waited for (on_wait() each poll) up to WAIT_S, then fetch_lock.Busy is
    raised; nothing runs without holding it. Inside, check again whether it is still missing: the other process may
    have got it. model_fetch.fetch() and env_build.build() take the same lock themselves (nested here)."""
    from letitedit.core import fetch_lock
    return fetch_lock.held(kind, name, on_wait=on_wait)


def _other(kind, name):
    """The pid of another live process getting this model or building this environment (-1 while its note can't be
    read yet), or None."""
    from letitedit.core import fetch_lock
    return fetch_lock.holder(kind, name)


def _background(pid):
    """' (1.2 GB of 2.4 GB)' when pid is the running background fetch (its status), else None."""
    try:
        st = json.loads(STATUS.read_text(encoding='utf-8-sig'))
        if st.get('pid') != pid or st.get('state') != 'working':
            return None
        import letitedit.core.model_fetch as mf
        total = st.get('total_bytes') or 0
        return f" ({mf.human(st.get('done_bytes') or 0)} of {mf.human(total)})" if total else ''
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def _wait_for_other(kind, name, feature):
    """Wait while another process gets this one (the background fetch after setup, or another letitedit process), so
    it is never fetched twice or built over another build. Returns the seconds waited (0: nobody else was getting it)."""
    pid = _other(kind, name)
    if pid is None:
        return 0
    t0 = time.monotonic()
    said = None
    what = f"{(feature or name)[:1].upper()}{(feature or name)[1:]}"
    while pid is not None and time.monotonic() - t0 < WAIT_S:
        bg = _background(pid)
        text = (f"{what}: waiting for the download letitedit started in the background{bg}, first time only"
                if bg is not None else f"{what}: waiting for another letitedit process that is getting it, first time only")
        if text != said:
            _say(text)
            _card(text)
            said = text
        time.sleep(POLL_S)
        pid = _other(kind, name)
    _card(None)
    waited = round(time.monotonic() - t0, 1)
    _log({'kind': kind, 'name' if kind == 'env' else 'id': name, 'feature': feature,
          'result': 'waited for the background download', 'seconds': waited})
    return waited


def _env(name, feature):
    if not name or ('env', name) in _ok:
        return
    import letitedit.core.env_build as eb
    try:
        if not eb.is_ready(name):
            _wait_for_other('env', name, feature)
        if eb.is_ready(name):
            _ok.add(('env', name))
            return
        p = eb.plan(name)
    except (KeyError, FileNotFoundError, ValueError) as ex:   # no recipe: leave it to the feature
        _log({'kind': 'env', 'name': name, 'feature': feature, 'result': f'no recipe ({ex})'})
        return
    _say(f'{feature or name}: ' + eb.describe(p))
    if eb._setting() == 'auto':     # 'ask' and 'never' refuse below, with the size: nothing downloads
        _tell(feature or name, p['download_text'])
    t0 = time.monotonic()
    try:
        with fetching('env', name):
            eb.ensure(name, progress=_say)
    except Exception as ex:
        _card(None)
        _log({'kind': 'env', 'name': name, 'feature': feature, 'form': p.get('form'),
              'download_bytes': p.get('download_bytes'), 'result': f'{type(ex).__name__}: {ex}'})
        raise
    _card(None)
    _ok.add(('env', name))
    _log({'kind': 'env', 'name': name, 'feature': feature, 'form': p.get('form'),
          'download_bytes': p.get('download_bytes'), 'installed_bytes': p.get('installed_bytes'),
          'result': 'built', 'seconds': round(time.monotonic() - t0, 1)})


def _model(mid, feature):
    if ('model', mid) in _ok:
        return
    import letitedit.core.model_fetch as mf
    _wait_for_other('model', mid, feature)
    try:
        p = mf.plan([mid])
    except (KeyError, FileNotFoundError, ValueError) as ex:   # not in the manifest: leave it to the feature
        _log({'kind': 'model', 'id': mid, 'feature': feature, 'result': f'not in the manifest ({ex})'})
        return
    if not p['download_bytes'] and all(s['present'] for s in p['models']):
        _ok.add(('model', mid))
        return
    _say(f"{feature or mid}: {mid} and what it needs: {p['download_text']} to download "
         f"({p['disk_free_text']} free)")
    told = None
    if mf._setting() == 'auto':     # 'ask' and 'never' refuse below, with the size: nothing downloads
        told = _tell(feature or mid, p['download_text'])
    t0 = time.monotonic()
    try:
        with fetching('model', mid):
            # short of room the card says it waits, not that it downloads; once there is room, that it downloads
            mf.ensure(mid, waiting=lambda text: _card(text if text is not None else told))
    except Exception as ex:
        _card(None)
        _log({'kind': 'model', 'id': mid, 'feature': feature, 'download_bytes': p['download_bytes'],
              'result': f'{type(ex).__name__}: {ex}'})
        raise
    _card(None)
    _ok.add(('model', mid))
    _log({'kind': 'model', 'id': mid, 'feature': feature, 'download_bytes': p['download_bytes'],
          'result': 'downloaded', 'seconds': round(time.monotonic() - t0, 1)})


def downloads_allowed():
    """settings.json model_downloads is 'auto' (the default): what a first use needs may be downloaded now."""
    import letitedit.core.model_fetch as mf
    return mf._setting() == 'auto'


def downloads_setting():
    """settings.json model_downloads as it reads now: 'auto' (the default), 'ask' or 'never'."""
    import letitedit.core.model_fetch as mf
    return mf._setting()


def program_zip(pin, into, feature):
    """A pinned program that comes as a zip (macOS: motion graphics' browser), fetched on first use as a model is:
    pin = {'id', 'title', 'url', 'bytes', 'sha256', 'origin', 'licence'}. 'ask' and 'never' refuse with the size."""
    import letitedit.core.model_fetch as mf
    size = mf.human(pin['bytes'])
    if not downloads_allowed():
        raise mf.ModelMissing(f"{pin['title']} ({size} to download) is not on this computer, and downloads are turned off "
                              f"(settings.json model_downloads is '{mf._setting()}'). It comes from {pin['origin']} "
                              f"({pin['licence']}).")
    with _lock:
        _say(f"{feature}: {pin['title']}: {size} to download")
        _tell(feature, size)
        t0 = time.monotonic()
        try:
            got = mf.fetch_zip(pin['url'], into, pin['bytes'], pin['sha256'], pin['id'], pin['origin'], pin['title'])
        except Exception as ex:
            _card(None)
            _log({'kind': 'program', 'id': pin['title'], 'feature': feature, 'download_bytes': pin['bytes'],
                  'result': f'{type(ex).__name__}: {ex}'})
            raise
        _card(None)
        _log({'kind': 'program', 'id': pin['title'], 'feature': feature, 'download_bytes': got['bytes'],
              'sha256': got['sha256'], 'result': 'downloaded', 'seconds': round(time.monotonic() - t0, 1)})
    return got


def forget(model):
    """Look for this model again at its next use."""
    _ok.discard(('model', model))


def need(env=None, models=(), feature=''):
    with _lock:
        _env(env, feature)
        for m in models or ():
            _model(m, feature)


def ready(python, models=()):
    """True when need_for_python would fetch nothing: the environment is complete and every model, with what it needs,
    is on this PC. Downloads nothing, and never waits for a download: need() holds _lock while one runs, and the hardware
    reading asks this."""
    import letitedit.core.env_build as eb
    import letitedit.core.model_fetch as mf
    env = env_of(python)
    return (eb.is_ready(env) if env else os.path.exists(python)) and all(s['present'] for s in mf.plan(models)['models'])


def env_of(python):
    """The environment name when python is <envs>\\<name>\\Scripts\\python.exe, else None."""
    try:
        import letitedit.core.env_build as eb
        p = Path(python).resolve() if Path(python).exists() else Path(os.path.abspath(python))
        envs = Path(eb.ENVS_HOME).resolve() if Path(eb.ENVS_HOME).exists() else Path(os.path.abspath(eb.ENVS_HOME))
        if not host.WINDOWS:      # a venv's bin/python is a link to the base Python: follow its folder, never the file
            p = Path(os.path.abspath(python))
            home = p.parent.parent.resolve() if p.parent.parent.exists() else p.parent.parent
            return home.name if p.name.startswith('python') and p.parent.name == 'bin' and home.parent == envs else None
        if p.name.lower() == 'python.exe' and p.parent.name.lower() == 'scripts' and \
                p.parent.parent.parent == envs:
            return p.parent.parent.name
    except Exception:  # noqa: BLE001
        pass
    return None


def need_for_python(python, models=(), feature=''):
    need(env_of(python), models, feature)


def optional(models=(), env=None, feature=''):
    try:
        need(env, models, feature)
        return True
    except Exception as ex:  # noqa: BLE001 - the feature has a fallback
        _say(f'{feature}: not fetched ({ex}); using the fallback')
        import letitedit.core.model_fetch as mf
        # a download that began (or had no room) is said, not only fallen back from; one the settings refuse is not
        why = (ex.plain or mf.UNFINISHED) if isinstance(ex, mf.FetchError) else str(ex) if isinstance(ex, OSError) else None
        if why:
            why = why.rstrip('.')
            name = feature or 'A part of letitedit'
            say_in_reply(f'{name[:1].upper()}{name[1:]}: {why}. What works without it was used instead')
        return False
