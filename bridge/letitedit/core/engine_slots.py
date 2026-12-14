"""Engine renders running at once on a PC with 16 GB or less, capped by free memory (#167).

#154 measured New video on a 16 GB PC running up to 5 export-engine processes (melt) at once: a check's frames, a
caption fit, a playback preview and an export's chunks overlapping, each started by its own process, about 1.8 GB each.
One export on its own already sizes its chunks to the memory (render_queue.memory_slots); this is the cap across every
letitedit process: a new engine render starts only when ENGINE_GB is free for it, counting the renders still starting
up (started through here in the last RAMP_S: their memory doesn't show yet), so the PC runs about one engine per
ENGINE_GB free. When no engine runs, one always starts.

A render never starts just because it waited long: it waits while engines run and memory is short (they end, so the
wait ends), saying so in memory_room's log every PROGRESS_S. A caller that can show progress and be cancelled (an
export) waits as long as it takes (waiting(on_wait, limit_s=None)); any other gives up after WAIT_S with EngineBusy, a
plain "try again" error, and nothing is started. When the PC-wide start lock can't be had within LOCK_WAIT_S, or the
start can't be recorded (the new render is then stopped), the same EngineBusy: no start goes ahead unsynchronised.

  may_start(free_gb, young)   True when an engine may start now: free_gb (the smaller of RAM free and commit free)
                              holds ENGINE_GB for each render still starting and for this one
  engine_pids()               the engine processes (melt) running on the PC now, whoever started them
  turn(args)                  context manager around starting a program: for an engine render (is_engine_render) on a
                              small PC (memory_room.small_pc), waits for its place holding nothing, then holds the
                              PC-wide start lock (START_LOCK beside memory_room's files) over the last check and the
                              start, so two processes never take the same place. Yields {'waited_s', 'engines',
                              'free_gb'}; the caller puts the started program's 'pid' in it, and on leaving the start is
                              recorded (a file engine.started.<pid>: it counts as starting for RAMP_S). None: no cap
  waiting(on_wait, limit_s)   context manager: renders this thread starts call on_wait({'waited_s', 'engines',
                              'starting', 'free_gb'}) about every POLL_S while they wait (it may raise to cancel the
                              wait: nothing starts) and give up after limit_s (None: never)
  install()                   wraps subprocess.Popen so every engine render this process starts takes its turn; a
                              refusal (EngineBusy, a cancelled wait) is raised to the caller, never launched anyway
                              (render_lock installs it on import, as it does its own wrapper)

Programs that aren't renders (melt -query, a probe to the null or xml consumer, any other program) start at once.
LETITEDIT_ENGINE_CAP: 'off' never caps; 'on' caps on any PC (tests); unset: on a small PC only, and not when
LETITEDIT_RENDER_PARALLEL is set by hand (the export's own count is taken as it is). LETITEDIT_ENGINE_WAIT_S: WAIT_S.
"""
from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import threading
import time
from pathlib import Path



def _setting(name, default):
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return float(default)


ENGINE_GB = 2.0         # #167: about one engine per 2 GB free (each committed about 1.8 GB in #154's New video run)
RAMP_S = 15.0           # a render started this recently hasn't taken its memory yet: it is counted at ENGINE_GB
WAIT_S = _setting('LETITEDIT_ENGINE_WAIT_S', 1800)   # the longest a render waits without on_wait: then EngineBusy
POLL_S = 1.0
PROGRESS_S = 60.0       # a waiting render says so in the log this often
LOCK_WAIT_S = 30.0      # the start lock is held only over a check and a start: not had in this long, EngineBusy
RECORD_TRIES = 20       # writing a start's record: tries, RECORD_RETRY_S apart (a file briefly held by another program)
RECORD_RETRY_S = 0.1
START_LOCK = 'engine.start.lock'
STARTED = 'engine.started.'     # engine.started.<pid>: a render started through turn() (its start time inside)


class EngineBusy(RuntimeError):
    """A render was not started (the PC is short of memory and kept busy, or the start couldn't be synchronised).
    Nothing was started; trying again later works."""
ENGINE_NAMES = {'melt', 'melt.exe'}
_PATCHED = '_letitedit_engine_slots'
_local = threading.local()


def is_engine_render(args):
    """True for a melt run that draws to a file (its consumer is avformat): an export's chunk, a check's frames or
    range, a preview. melt -query, a probe and the xml or null consumers are not renders."""
    if isinstance(args, (str, bytes, os.PathLike)) or not args:
        return False
    try:
        parts = [os.fsdecode(a) if isinstance(a, (bytes, os.PathLike)) else str(a) for a in args]
    except TypeError:
        return False
    if Path(parts[0]).name.lower() not in ENGINE_NAMES:
        return False
    for i, part in enumerate(parts[:-1]):
        if part == '-consumer' and parts[i + 1].lower().startswith('avformat'):
            return True
    return False


def enabled():
    setting = (os.environ.get('LETITEDIT_ENGINE_CAP') or '').strip().lower()
    if setting == 'off':
        return False
    if setting == 'on':
        return True
    if 'LETITEDIT_RENDER_PARALLEL' in os.environ:
        return False
    import letitedit.core.memory_room as memory_room
    return memory_room.small_pc()


def may_start(free_gb, young):
    """True when free_gb holds ENGINE_GB for each of the `young` engines still starting and for one more."""
    return free_gb is None or free_gb >= ENGINE_GB * (int(young) + 1)


def engine_pids():
    """Process ids of the engine (melt) processes running on the PC now, whoever started them."""
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes

        class Entry(ctypes.Structure):
            _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('th32ProcessID', wintypes.DWORD),
                        ('th32DefaultHeapID', ctypes.c_void_p), ('th32ModuleID', wintypes.DWORD),
                        ('cntThreads', wintypes.DWORD), ('th32ParentProcessID', wintypes.DWORD),
                        ('pcPriClassBase', ctypes.c_long), ('dwFlags', wintypes.DWORD),
                        ('szExeFile', ctypes.c_char * 260)]
        k32 = ctypes.windll.kernel32
        k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        snap = k32.CreateToolhelp32Snapshot(0x2, 0)
        if not snap or snap == wintypes.HANDLE(-1).value:
            return []
        pids = []
        try:
            entry = Entry()
            entry.dwSize = ctypes.sizeof(Entry)
            ok = k32.Process32First(snap, ctypes.byref(entry))
            while ok:
                if entry.szExeFile.decode('mbcs', 'replace').lower() in ENGINE_NAMES:
                    pids.append(int(entry.th32ProcessID))
                ok = k32.Process32Next(snap, ctypes.byref(entry))
        finally:
            k32.CloseHandle(snap)
        return pids
    if os.path.isdir('/proc'):
        pids = []
        for name in os.listdir('/proc'):
            if name.isdigit():
                with contextlib.suppress(OSError):
                    if Path('/proc', name, 'comm').read_text(errors='replace').strip() in ENGINE_NAMES:
                        pids.append(int(name))
        return pids
    try:   # macOS: no /proc
        out = subprocess.run(['ps', '-Ao', 'pid=,comm='], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    pids = []
    for line in out.splitlines():
        pid, _, command = line.strip().partition(' ')
        if pid.isdigit() and Path(command.strip()).name in ENGINE_NAMES:
            pids.append(int(pid))
    return pids


def _record(pid):
    import letitedit.core.memory_room as memory_room
    return memory_room.folder() / f'{STARTED}{int(pid)}'


def _recent_starts(running, now):
    """[[pid, time]] of the renders started through turn() in the last RAMP_S that still run (read under the start
    lock). The record of a render no longer running, or started longer ago, is removed (left when it can't be: it is
    ignored by its time and pid)."""
    import letitedit.core.memory_room as memory_room
    folder = memory_room.folder()
    alive, out = set(running), []
    try:
        names = [n for n in os.listdir(folder) if n.startswith(STARTED) and n[len(STARTED):].isdigit()]
    except OSError:
        return []
    for name in names:
        pid = int(name[len(STARTED):])
        try:
            started = float((folder / name).read_text(encoding='utf-8-sig').strip())
        except (OSError, ValueError):
            started = None
        if started is not None and pid in alive and 0 <= now - started < RAMP_S:
            out.append([pid, started])
        else:
            with contextlib.suppress(OSError):
                (folder / name).unlink()
    return out


def _record_start(pid, now):
    """The render just started counts as starting for RAMP_S: its own file, written under the start lock (a new file
    per render, so another program reading an older record never blocks it). Retried while the file is briefly held;
    EngineBusy when it still can't be written."""
    target = _record(pid)
    error = None
    for _ in range(RECORD_TRIES):
        try:
            target.write_text(repr(float(now)), encoding='utf-8')
            return
        except OSError as e:
            error = e
            time.sleep(RECORD_RETRY_S)
    raise EngineBusy(f'The render was stopped: its start could not be recorded for the PC-wide render count ({error}). '
                     'Try again.')


def _free_gb():
    import letitedit.core.memory_room as memory_room
    available, commit = memory_room.memory_gb()
    known = [v for v in (available, commit) if v is not None]
    return min(known) if known else None


@contextlib.contextmanager
def _start_lock():
    """The PC-wide lock over one check-and-start (a byte lock on START_LOCK; every process's starts wait for it).
    EngineBusy when it isn't had within LOCK_WAIT_S: no start goes ahead without it."""
    import letitedit.core.host as host
    import letitedit.core.memory_room as memory_room
    path = memory_room.folder() / START_LOCK
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o666)
    try:
        deadline = time.monotonic() + LOCK_WAIT_S
        while True:
            try:
                os.lseek(handle, 0, 0)
                host.lock_byte(handle)
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise EngineBusy(f'The render did not start: another letitedit render kept the PC-wide start lock '
                                     f'for {LOCK_WAIT_S:g} s. Nothing was started. Try again.') from None
                time.sleep(0.05)
        try:
            yield
        finally:
            with contextlib.suppress(OSError):
                os.lseek(handle, 0, 0)
                host.unlock_byte(handle)
    finally:
        os.close(handle)


@contextlib.contextmanager
def waiting(on_wait=None, limit_s=WAIT_S):
    """Renders this thread starts inside: on_wait(info) about every POLL_S while one waits for its place (raise in it to
    cancel: nothing starts, the error reaches the caller), and EngineBusy after limit_s of waiting (None: no limit)."""
    before = (getattr(_local, 'on_wait', None), getattr(_local, 'limit_s', WAIT_S))
    _local.on_wait, _local.limit_s = on_wait, limit_s
    try:
        yield
    finally:
        _local.on_wait, _local.limit_s = before


def _place():
    """Under the start lock: (running, starts, free, may it start now)."""
    running = engine_pids()
    starts = _recent_starts(running, time.time())
    free = _free_gb()
    return running, starts, free, not running or may_start(free, len(starts))


@contextlib.contextmanager
def turn(args):
    """Around starting `args`: an engine render on a capped PC waits for its place (see the module's docstring), then
    the start lock is held while the body runs (put only the start itself in it) and the start is recorded on leaving.
    Raises EngineBusy (or what on_wait raised) instead of yielding when it can't start."""
    if getattr(_local, 'inside', False) or not is_engine_render(args) or not enabled():
        yield None
        return
    _local.inside = True
    try:
        on_wait, limit = getattr(_local, 'on_wait', None), getattr(_local, 'limit_s', WAIT_S)
        what = Path(str(args[0])).name
        t0 = time.monotonic()
        said = None
        while True:
            with _start_lock():
                running, starts, free, ok = _place()
                if ok:
                    waited = round(time.monotonic() - t0, 1)
                    if said is not None:
                        _log(f'engine render started after {waited:g} s: {len(running)} engine(s) running, '
                             f'{_round(free)} GB free ({what})')
                    place = {'waited_s': waited, 'engines': len(running), 'free_gb': _round(free)}
                    yield place
                    if place.get('pid'):
                        _record_start(place['pid'], time.time())
                    return
            waited = time.monotonic() - t0
            info = {'waited_s': round(waited, 1), 'engines': len(running), 'starting': len(starts),
                    'free_gb': _round(free)}
            if said is None or time.monotonic() - said >= PROGRESS_S:
                said = time.monotonic()
                _log(f'engine render waits ({waited:.0f} s so far): {len(running)} engine(s) running '
                     f'({len(starts)} starting), {_round(free)} GB free, {ENGINE_GB:g} GB wanted per render ({what})')
            if limit is not None and waited >= limit:
                _log(f'engine render not started after {waited:.0f} s ({what})')
                raise EngineBusy(f'The render did not start: for {waited / 60:.0f} min the PC had {len(running)} '
                                 f'engine render(s) running and only {_round(free)} GB of memory free (each needs '
                                 f'about {ENGINE_GB:g} GB). Nothing was started. Try again when they have finished.')
            if on_wait is not None:
                on_wait(info)
            time.sleep(POLL_S)
    finally:
        _local.inside = False


def _round(value):
    return None if value is None else round(value, 1)


def _log(message):
    import letitedit.core.memory_room as memory_room
    memory_room._log(message)


def _stop(proc):
    """A program just started that may not run: ended, and its pipes closed."""
    with contextlib.suppress(Exception):
        proc.kill()
    with contextlib.suppress(Exception):
        proc.wait(timeout=10)
    for pipe in (proc.stdin, proc.stdout, proc.stderr):
        if pipe is not None:
            with contextlib.suppress(Exception):
                pipe.close()


def install():
    """Wrap subprocess.Popen: an engine render started by this process takes its turn (turn) first."""
    if getattr(subprocess.Popen, _PATCHED, False):
        return
    original = subprocess.Popen.__init__

    def init(self, *args, **kwargs):
        gate = turn(args[0] if args else kwargs.get('args'))
        place = gate.__enter__()        # EngineBusy, or a cancelled wait: raised to the caller, nothing started
        try:
            original(self, *args, **kwargs)
        except BaseException:
            gate.__exit__(*sys.exc_info())
            raise
        if place is None:
            gate.__exit__(None, None, None)
            return
        place['pid'] = self.pid
        try:
            gate.__exit__(None, None, None)            # records the start (EngineBusy when it can't)
        except BaseException:
            _stop(self)                                # unrecorded, it would be invisible to the count: stopped
            raise

    subprocess.Popen.__init__ = init
    setattr(subprocess.Popen, _PATCHED, True)
