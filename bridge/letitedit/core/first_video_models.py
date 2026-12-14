r"""What a first video needs from the internet, fetched in the background after setup, so the first video doesn't stop
mid-run to download (#134 idea 3).

On a clean PC a first New video used to fetch about 2.4 GB at first use, in its own time: the speech model while it
logged the footage, the review's speech model and the text layers' FFmpeg in its review, and the "models" environment
(about 6.6 minutes to build) for sound separation. Setup now starts this fetch in its own process when it finishes;
setup never waits for it, and a video started before it is done waits for whatever it is still getting
(letitedit.core.first_use.fetching) instead of fetching it twice.

    wanted()            the items a first video uses on this PC, in the order a first video meets them:
                        [{'kind': 'model' | 'env', 'name', 'feature'}]
    plan()              the ones still missing, with their sizes: {'items', 'download_bytes', 'download_text'}
    run(progress=None)  get every missing item, one at a time, writing the status (STATUS); returns it
    start()             run() in a background process of its own, unless downloads are not 'auto', nothing is
                        missing or one is already running or starting: {'started', 'pid', 'download_text', 'why'}.
                        It reserves the start (state 'starting', with the run's token) before the process exists, and
                        from then on only that process writes the status
    status()            the status file as written, with 'running' (its process alive, or a start reserved under
                        START_S ago), or {} before any
    stop()              end that process and what it started (the uninstaller, before it deletes what is being written)
    line(st=None)       the status in one plain line, for setup's window, or ''

An item is got holding its lock (letitedit.core.fetch_lock), and the setting is read again once it is held: downloads
turned to 'ask' or 'never' during a long wait start nothing. A refusal for disk space keeps its plain words (how much to
free on which drive) in the status and in line().

Never fetched here: music (its models are offered, never fetched by themselves), and anything a Look or a feature
needs only sometimes (cut-outs, voices, maps); those stay first-use downloads. The setting model_downloads 'ask' or
'never' means nothing starts. A failed item is noted in the status and the rest go on; the video then gets it at
first use, as before.

    python first_video_models.py --run [token] | --start | --status
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

if __name__ == '__main__':      # run as a file (setup's background process): the bridge folder on the path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from letitedit.core import first_use, host  # noqa: E402

STATUS = first_use.STATUS
START_S = 120       # a reserved start whose process has not written its status by then did not start
SPEECH_CPU = 'faster-whisper-medium-en'     # letitedit.footage.speech's CPU_MODEL_ID
SPEECH_GPU = 'whisper-large-v3-turbo'       # its GPU_MODEL_ID (only with the GPU whisper environment)
# (kind, name, feature) after the speech model, in the order a first video meets them
LATER = (('model', 'opencv-zoo-faces-tracking', 'faces in frame checks'),
         ('model', 'deepfilternet', 'voice clean-up'),
         ('model', 'whisper-cpp-base-en', "the review's transcript"),
         ('model', 'ffmpeg-vidstab', 'text layers'),
         ('env', 'models', 'sound separation'),
         ('model', 'htdemucs', 'sound separation'))
WINDOWS_ONLY = {'ffmpeg-vidstab'}           # off Windows the text layers use the system FFmpeg: nothing to fetch


def _speech_model():
    """The speech model a first video uses here, or None when it is already in whisper's own cache (speech uses that)."""
    try:
        import letitedit.core.hardware as hardware
        gpu = hardware.speech_engine() == 'gpu'
    except Exception:  # noqa: BLE001 - no reading: the processor's model, which every PC can run
        gpu = False
    if gpu and (Path.home() / '.cache' / 'whisper' / 'large-v3-turbo.pt').is_file():
        return None
    return SPEECH_GPU if gpu else SPEECH_CPU


def wanted():
    speech = _speech_model()
    items = [{'kind': 'model', 'name': speech, 'feature': 'speech model'}] if speech else []
    items += [{'kind': k, 'name': n, 'feature': f} for k, n, f in LATER if host.WINDOWS or n not in WINDOWS_ONLY]
    return items


def _missing(item):
    """(missing bytes, plain size) for one item, or None when it is on this PC or this PC has no form of it."""
    if item['kind'] == 'env':
        import letitedit.core.env_build as eb
        try:
            p = eb.plan(item['name'])
        except (KeyError, FileNotFoundError, ValueError):
            return None
        if p['ready'] or p['form'] is None:
            return None
        return p.get('download_bytes') or 0, p['download_text']
    import letitedit.core.model_fetch as mf
    try:
        p = mf.plan([item['name']])
    except (KeyError, FileNotFoundError, ValueError, TypeError):
        return None
    if all(s['present'] or s.get('unavailable') for s in p['models']):     # here, or no build for this system
        return None
    return p['download_bytes'], p['download_text']


def plan():
    import letitedit.core.model_fetch as mf
    items = []
    for item in wanted():
        got = _missing(item)
        if got is not None:
            items.append({**item, 'bytes': got[0], 'size_text': got[1]})
    total = sum(i['bytes'] for i in items)
    return {'items': items, 'download_bytes': total, 'download_text': mf.human(total)}


def _write(st):
    try:
        STATUS.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATUS.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(st, indent=1), encoding='utf-8')
        os.replace(tmp, STATUS)
    except OSError:
        pass


class DownloadsOff(RuntimeError):
    """The setting was turned to 'ask' or 'never' while this waited for its turn."""


OFF = 'model_downloads is no longer auto'


def _no_room(ex):
    """cache_budget's plain words when ex is a refusal for disk space, else None."""
    text = str(ex)
    return text if isinstance(ex, OSError) and text.startswith('Not enough disk space') else None


def _get(item, progress):
    """One item, holding its lock; a video already getting it is waited for (never fetched twice)."""
    with first_use.fetching(item['kind'], item['name']):
        if _missing(item) is None:      # got by someone else meanwhile
            return
        if not first_use.downloads_allowed():       # turned off while this waited: nothing starts
            raise DownloadsOff(OFF)
        if item['kind'] == 'env':
            import letitedit.core.env_build as eb
            eb.ensure(item['name'], progress=lambda text: progress(item, None, None, text))
            return
        import letitedit.core.model_fetch as mf
        # short of room it waits, and the status says so (as for an environment); the line goes once it goes on
        mf.fetch([item['name']], progress=lambda label, got, total: progress(item, got, total, label),
                 waiting=lambda text: progress(item, None, None, text or 'downloading'))


def run(progress=None, token=None):
    """Get every missing item, one at a time; the status file says where it is. Returns the final status. token: the
    one start() wrote for this run (its pid may be a launcher's: a Windows venv's pythonw starts the real Python)."""
    other = status()
    if other.get('running') and other.get('pid') != os.getpid() and (token is None or other.get('token') != token):
        return other        # a second start: the first one goes on
    p = plan()
    st = {'pid': os.getpid(), 'process_started': first_use._started(os.getpid()), 'token': token, 'state': 'working',
          'started': time.strftime('%Y-%m-%d %H:%M:%S'),
          'total_bytes': p['download_bytes'], 'done_bytes': 0, 'current': None, 'done': [], 'failed': [],
          'items': [{k: i[k] for k in ('kind', 'name', 'feature', 'bytes')} for i in p['items']]}
    _write(st)
    done_before = 0
    last = [0.0]
    files = {}      # the item's files so far (each file's count starts again at 0): label -> bytes

    def note(item, got, total, text):
        st['current'] = item['feature']
        if got is None and text:        # an environment's build says what it does; waiting for room is worth showing
            if text.startswith('Waiting for disk space'):
                st['waiting'] = text
            else:
                st.pop('waiting', None)
        if got is not None:
            files[text] = got
            st['done_bytes'] = done_before + min(sum(files.values()), item['bytes'] or sum(files.values()))
        now = time.monotonic()
        if now - last[0] >= 1.0:
            last[0] = now
            _write(st)
        if progress:
            progress(line(st))

    if not first_use.downloads_allowed():
        st.update(state='off', finished=time.strftime('%Y-%m-%d %H:%M:%S'),
                  why='model_downloads is not auto: each one is fetched (or asked for) at first use')
        _write(st)
        return st
    for item in p['items']:
        if not first_use.downloads_allowed():       # the person turned downloads off meanwhile: the rest wait
            st['failed'].append({'name': item['name'], 'why': OFF})
            continue
        st['current'] = item['feature']
        files.clear()
        _write(st)
        t0 = time.monotonic()
        try:
            _get(item, note)
            st['done'].append({'name': item['name'], 'seconds': round(time.monotonic() - t0, 1)})
        except DownloadsOff:
            st['failed'].append({'name': item['name'], 'why': OFF})
        except Exception as ex:  # noqa: BLE001 - the video gets it at first use, as before
            fail = {'name': item['name'], 'why': f'{type(ex).__name__}: {ex}'[:300]}
            if _no_room(ex):
                fail['space'] = _no_room(ex)[:400]
            st['failed'].append(fail)
        st.pop('waiting', None)
        done_before += item['bytes']
        st['done_bytes'] = done_before
        _write(st)
    st.update(state='done', current=None, finished=time.strftime('%Y-%m-%d %H:%M:%S'))
    _write(st)
    if progress:
        progress(line(st))
    return st


def status():
    try:
        st = json.loads(STATUS.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {}
    if st.get('state') == 'starting':       # reserved by start(); its process has not written yet
        st['running'] = 0 <= time.time() - (st.get('reserved') or 0) < START_S
        return st
    pid = st.get('pid')
    now = first_use._started(pid) if isinstance(pid, int) else None
    # alive, and the same process (a pid Windows gave to a newer process after a restart is not it)
    st['running'] = (st.get('state') == 'working' and now is not None
                     and (st.get('process_started') is None or abs(now - st['process_started']) < 2))
    return st


def line(st=None):
    import letitedit.core.model_fetch as mf
    st = status() if st is None else st
    if not st:
        return ''
    if st.get('state') == 'off':
        return ''
    total, done = st.get('total_bytes') or 0, st.get('done_bytes') or 0
    if st.get('state') in ('working', 'starting') and st.get('running', True):
        if st.get('waiting'):
            return f"Getting what your first video needs in the background: {st['waiting']}. You can start now."
        return (f"Getting what your first video needs in the background: {mf.human(done)} of {mf.human(total)}"
                + (f" ({st['current']})" if st.get('current') else '') + '. You can start now.')
    if st.get('state') in ('working', 'starting'):
        return ("The background download stopped before it finished; anything still missing downloads when a video "
                'first needs it.')
    failed = st.get('failed') or []
    space = next((f['space'] for f in failed if f.get('space')), None)
    if space:       # it would fail at first use too: say what to free
        return (f"Got what your first video needs, except {', '.join(f['name'] for f in failed)}. {space} "
                'Anything still missing downloads when a video first needs it.')
    if failed:
        return (f"Got what your first video needs, except {', '.join(f['name'] for f in failed)}: "
                'it downloads when a video first needs it.')
    return f"Got what your first video needs ({mf.human(total)})." if total else ''


def start():
    """The fetch in a background process of its own, which outlives setup's window. The start is reserved in the status
    (state 'starting', the run's token) before the process exists, under a lock, so a second start() waits or sees it,
    and the process is the only writer of its status from then on (never overwritten by an older write of ours)."""
    import letitedit.core.model_fetch as mf
    from letitedit.core import fetch_lock
    if not first_use.downloads_allowed():
        return {'started': False, 'pid': None, 'download_text': '0 bytes',
                'why': 'model_downloads is not auto'}
    with fetch_lock.file_lock(STATUS.with_name(STATUS.name + '.lock'), wait_s=60, poll_s=0.1,
                              what="the first video's background download"):
        st = status()
        if st.get('running'):
            return {'started': False, 'pid': st.get('pid'), 'download_text': mf.human(st.get('total_bytes') or 0),
                    'why': 'already running'}
        p = plan()
        if not p['items']:
            return {'started': False, 'pid': None, 'download_text': '0 bytes', 'why': 'nothing missing'}
        token = uuid.uuid4().hex
        _write({'state': 'starting', 'token': token, 'reserved': time.time(),
                'started': time.strftime('%Y-%m-%d %H:%M:%S'), 'total_bytes': p['download_bytes'], 'done_bytes': 0,
                'current': None, 'done': [], 'failed': [], 'items': []})
        exe = Path(sys.executable)
        quiet = exe.with_name('pythonw.exe')
        cmd = [str(quiet if host.WINDOWS and quiet.is_file() else exe), '-I', str(Path(__file__).resolve()), '--run',
               token]
        kw = {'stdin': subprocess.DEVNULL, 'stdout': subprocess.DEVNULL, 'stderr': subprocess.DEVNULL,
              'cwd': str(Path(__file__).resolve().parents[2])}
        if host.WINDOWS:
            kw['creationflags'] = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED_PROCESS, NEW_PROCESS_GROUP, NO_WINDOW
        else:
            kw['start_new_session'] = True
        try:
            proc = subprocess.Popen(cmd, **kw)
        except BaseException:
            _unreserve(token)
            raise
    return {'started': True, 'pid': proc.pid, 'download_text': p['download_text'], 'why': ''}


def stop():
    """End a running fetch and the programs it started. Only the process the status names, by its id and the time it
    started, so an id Windows has since given to another program is left alone. True when there was one."""
    until = time.time() + 10
    while (st := status()).get('state') == 'starting' and st['running'] and time.time() < until:
        time.sleep(0.2)                     # its process is on its way and says who it is in a moment
    if not st.get('running') or st.get('process_started') is None:
        return False
    if host.WINDOWS:
        subprocess.run(['taskkill', '/F', '/T', '/PID', str(st['pid'])], capture_output=True, stdin=subprocess.DEVNULL,
                       creationflags=0x08000000, timeout=30)
    else:
        host.kill_tree(st['pid'])
    until = time.time() + 10
    while status().get('running') and time.time() < until:      # its lock files can be deleted once it has gone
        time.sleep(0.1)
    return True


def _unreserve(token):
    """Take back a start that never got its process (only while the status is still that reservation)."""
    try:
        st = json.loads(STATUS.read_text(encoding='utf-8-sig'))
        if st.get('state') == 'starting' and st.get('token') == token:
            STATUS.unlink()
    except (OSError, ValueError):
        pass


if __name__ == '__main__':
    arg = (sys.argv[1:] or ['--status'])[0]
    if arg == '--run':
        print(json.dumps(run(token=(sys.argv[2:] or [None])[0]), indent=1))
    elif arg == '--start':
        print(json.dumps(start()))
    else:
        print(line() or json.dumps(status()))
