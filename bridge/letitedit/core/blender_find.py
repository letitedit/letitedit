r"""Blender for the 3D tools (letitedit_3d, and the vfx effects tool_popup, bus_drive, explosion and blender): found on
this PC, or fetched on first use (#168).

    find(prefer='system')     -> the path of a Blender on this PC, or None: LETITEDIT_BLENDER, then (prefer 'system')
                                 an installed Blender (newest under Program Files\Blender Foundation, the Mac's
                                 /Applications, `blender` on PATH) before letitedit's own portable copy under
                                 vfx\blender, or the other way round (prefer 'portable')
    ensure(feature, prefer)   -> that path; when there is none, on Windows letitedit's own copy (PIN: the official
                                 Blender 4.5 LTS zip, size and SHA-256 checked) is downloaded now, as a model is on first
                                 use (settings.json model_downloads 'auto', the default); otherwise BlenderMissing
    unavailable()             -> None when ensure() would give a Blender (one is here, or it may be downloaded now);
                                 else the plain fact, with what to do

The default install has no Blender (#154): its 3D tools stopped with "Blender not found at ...". The download is
recorded under PIN['id'] in models\downloaded.json, so the uninstaller takes it away again. One caller at a time (this
program's threads and other letitedit programs) looks and fetches: a second first use waits and then finds the copy.
"""
from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from letitedit.core import host
from letitedit.core import paths as _paths

ROOT = Path(os.path.normpath(os.environ.get('LETITEDIT_ROOT') or _paths.CODE_ROOT))
# the same folder setup_vfx.py unpacks into (vfx config's blender_exe looks there too)
PORTABLE = Path(os.environ.get('LETITEDIT_VFX', ROOT / 'vfx')) / 'blender'
FETCHED = PORTABLE / 'fetched'
# The official Windows zip of Blender 4.5 LTS (the version the vfx effects were made on; letitedit_3d runs on it too):
# the same file and SHA-256 setup_vfx.py has pinned since October; its size as downloaded then.
PIN = {'id': 'blender-4.5.14-windows-x64', 'title': 'Blender 4.5 LTS (for 3D effects)', 'version': '4.5.14',
       'url': 'https://download.blender.org/release/Blender4.5/blender-4.5.14-windows-x64.zip',
       'bytes': 398661046, 'sha256': 'b9533d2397ac1984db4466fb23a7a4649391cca93f6e84209f9bcc60d071c8b9',
       'origin': 'https://www.blender.org/download/', 'licence': 'GPL-3.0-or-later (run as a separate program)'}
INSIDE = 'blender-4.5.14-windows-x64/blender.exe'
PIN_SIZE = f"{PIN['bytes'] / 2 ** 20:.0f} MB"
WHERE = 'https://www.blender.org/download/'
OLDEST = (4, 2)       # render3d_blender.py and the vfx runner know EEVEE Next (4.2) and EEVEE (5.x); older ones are passed by
_versions = {}


class BlenderMissing(RuntimeError):
    """No Blender on this PC and none fetched: str(e) is the plain fact and what to do."""


def _version(path):
    """(major, minor, patch) from the folder's name (Blender 5.2, blender-4.5.14-windows-x64), else (0, 0, 0)."""
    m = re.search(r'(\d+)\.(\d+)(?:\.(\d+))?', str(Path(path).parent.name) + ' ' + str(Path(path).parent.parent.name))
    return tuple(int(x or 0) for x in m.groups()) if m else (0, 0, 0)


def _new_enough(path):
    """A Blender these tools run on: its version from its folder's name, else from `blender --version` (once)."""
    v = _version(path)
    if v == (0, 0, 0):
        if str(path) not in _versions:
            try:
                r = subprocess.run([str(path), '--version'], capture_output=True, text=True, timeout=60,
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                m = re.search(r'Blender (\d+)\.(\d+)(?:\.(\d+))?', r.stdout or '')
                _versions[str(path)] = tuple(int(x or 0) for x in m.groups()) if m else (0, 0, 0)
            except (OSError, subprocess.SubprocessError):
                _versions[str(path)] = (0, 0, 0)
        v = _versions[str(path)]
    return v[:2] >= OLDEST


def _system():
    out = []
    if host.WINDOWS:
        for base in {os.environ.get('ProgramFiles') or r'C:\Program Files', r'C:\Program Files'}:
            out += sorted(Path(base, 'Blender Foundation').glob('Blender*/blender.exe'), key=_version, reverse=True)
    elif host.MAC:
        out.append(Path('/Applications/Blender.app/Contents/MacOS/Blender'))
    which = shutil.which('blender')
    if which:
        out.append(Path(which))
    return [p for p in out if p.is_file() and _new_enough(p)]


def _portable():
    name = 'blender.exe' if host.WINDOWS else 'blender'
    found = sorted(PORTABLE.glob(f'blender-*/{name}')) + sorted(FETCHED.glob(f'blender-*/{name}'))
    if host.MAC:
        found.append(PORTABLE / 'Blender.app' / 'Contents' / 'MacOS' / 'Blender')
    return [p for p in found if p.is_file()]


def find(prefer='system'):
    env = os.environ.get('LETITEDIT_BLENDER')
    if env and Path(env).is_file():
        return Path(env)
    order = (_system() + _portable()) if prefer == 'system' else (_portable() + _system())
    return order[0] if order else None


def _downloads_allowed():
    import letitedit.core.first_use as first_use
    return first_use.downloads_allowed()


def unavailable():
    if find() is not None:
        return None
    if host.WINDOWS:
        if _downloads_allowed():
            return None
        import letitedit.core.model_fetch as mf
        return (f"Blender, which letitedit's 3D effects render with, is not on this PC, and downloads are turned off "
                f"(settings.json model_downloads is '{mf._setting()}'). Turn downloads on (letitedit gets its own "
                f"copy, {mf.human(PIN['bytes'])}, on first use), or install Blender 4.5 or newer from {WHERE}.")
    return (f"Blender, which letitedit's 3D effects render with, is not on this computer. Install Blender 4.5 or newer "
            f"from {WHERE} (or your package manager), or name its program in LETITEDIT_BLENDER.")


# Blender's EEVEE draws with OpenGL 4.3. A PC whose display has none (a virtual PC's basic display adapter) makes
# Blender itself crash ("No OpenGL vendor detected", EXCEPTION_ACCESS_VIOLATION) before its own fallback to Cycles can
# run, so the caller starts it again on Cycles (the processor), and every later render in this process goes there first.
_no_drawing = {'seen': False}


def eevee_crashed(log_text):
    """True when this EEVEE run's log says Blender found no OpenGL (and died for it); remembered for this process. Other
    crashes (a broken model, an agent's script) are not this, and are not retried."""
    if 'No OpenGL vendor detected' not in (log_text or ''):
        return False
    _no_drawing['seen'] = True
    return True


def eevee_works():
    """False once a Blender run in this process died for want of OpenGL: renders go to Cycles from then on."""
    return not _no_drawing['seen']


_turn = threading.Lock()
TURN_WAIT_S = 3600          # the longest a second caller waits while another fetches Blender


def _lock_file(handle, take):
    """host.lock_byte / unlock_byte by the platform this runs on (os.name, not host.WINDOWS, which the tests set to look
    at another system's answers)."""
    os.lseek(handle, 0, 0)
    if os.name == 'nt':
        import msvcrt
        msvcrt.locking(handle, msvcrt.LK_NBLCK if take else msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle, (fcntl.LOCK_EX | fcntl.LOCK_NB) if take else fcntl.LOCK_UN)


@contextlib.contextmanager
def _install_turn():
    """The one turn to look for Blender and fetch it: this program's threads, then other letitedit programs (a byte lock
    on a file beside the copy)."""
    deadline = time.monotonic() + TURN_WAIT_S
    if not _turn.acquire(timeout=TURN_WAIT_S):
        raise BlenderMissing("Blender is still being downloaded for another 3D render. Try again in a few minutes.")
    try:
        try:
            PORTABLE.mkdir(parents=True, exist_ok=True)
            handle = os.open(str(PORTABLE / '.fetch.lock'), os.O_RDWR | os.O_CREAT, 0o666)
        except OSError:
            handle = None           # a read-only install folder: the download says why when it tries
        try:
            while handle is not None:
                try:
                    _lock_file(handle, True)
                    break
                except OSError:
                    if time.monotonic() > deadline:
                        raise BlenderMissing("Blender is still being downloaded by another letitedit program. Try "
                                             "again in a few minutes.") from None
                    time.sleep(0.5)
            yield
        finally:
            if handle is not None:
                try:
                    _lock_file(handle, False)
                except OSError:
                    pass
                os.close(handle)
    finally:
        _turn.release()


def ensure(feature='3D effects', prefer='system'):
    path = find(prefer)
    if path is not None:
        return path
    with _install_turn():       # looked at again inside the turn: another caller may have just fetched it
        return _ensure_in_turn(feature, prefer)


def _ensure_in_turn(feature, prefer):
    path = find(prefer)
    if path is not None:
        return path
    why = unavailable()         # the download setting, read now, not before the wait
    if why:
        raise BlenderMissing(why)
    import letitedit.core.first_use as first_use
    import letitedit.core.model_fetch as mf
    if FETCHED.exists() and not (FETCHED / INSIDE).is_file():
        shutil.rmtree(FETCHED, ignore_errors=True)      # an earlier copy left unfinished: ours, made again
    try:
        first_use.program_zip(PIN, FETCHED, feature)
    except (mf.FetchError, OSError) as ex:      # OSError: no room on the drive (cache_budget.need_room says how much)
        said = (ex.plain or str(ex)) if isinstance(ex, mf.FetchError) else str(ex)
        raise BlenderMissing(f"Blender, which letitedit's 3D effects render with, could not be downloaded: "
                             f"{said.rstrip('.')}. Try again, or install Blender 4.5 or newer from {WHERE}.") from None
    path = FETCHED / INSIDE
    if not path.is_file():
        raise BlenderMissing(f"Blender was downloaded but {path} is missing. Install Blender 4.5 or newer from {WHERE}.")
    return path
