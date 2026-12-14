r"""Who is getting a model or building a model environment right now, across every letitedit process (#134 idea 3).

    held(kind, name, wait_s=WAIT_S, on_wait=None, what='')   held while this thread gets a model ('model', id) or builds
                        an environment ('env', name). An operating-system lock on a file beside what it guards
                        (models\.fetching-<id>.lock, envs\.fetching-<name>.lock), so every process that would get it
                        sees it, whatever its cache folder. A process that ends, however it ends (a crash, a restart),
                        lets go of it by itself: nothing is ever left held, and no marker is inspected, removed or
                        retaken by hand. The same thread may take it again inside (nested). Another holder is waited
                        for (on_wait() each poll) up to wait_s; then Busy is raised: nothing runs without holding it.
    holder(kind, name)  the pid of another process holding it (-1 while its note can't be read yet), or None
    file_lock(path, wait_s=..., poll_s=...)   the same lock on any file, for a short transaction (model_fetch's
                        downloaded.json)

While held, the file holds a note, {'pid', 'process_started', 'kind', 'name', 'started'}, so a waiting video can say
whose download it waits for (the background fetch's progress). On Windows the locked byte sits far past the note, so
the note stays readable. The lock files stay (tiny; deleting a file another process has open fails on Windows); the
uninstaller removes them.
"""
from __future__ import annotations

import contextlib
import errno
import json
import os
import threading
import time
from pathlib import Path

from letitedit.core import host

WAIT_S = 3 * 3600       # file_lock's default wait; held() waits first_use.WAIT_S, polling first_use.POLL_S
POLL_S = 2.0
LOCK_AT = 1 << 30       # Windows: the locked byte (past the note; locking past a file's end is allowed)
_BUSY = {errno.EACCES, errno.EAGAIN, errno.EDEADLK, getattr(errno, 'EWOULDBLOCK', errno.EAGAIN)}

_held = {}              # path key -> [thread ident, depth, fd]: what this process holds
_held_lock = threading.Lock()


class Busy(TimeoutError):
    """Another process (or thread) still held it when the wait ran out."""


def path(kind, name):
    if kind == 'env':
        import letitedit.core.env_build as eb
        return Path(eb.ENVS_HOME) / f'.fetching-{name}.lock'
    import letitedit.core.model_fetch as mf
    return Path(mf.MODELS_HOME) / f'.fetching-{name}.lock'


def _key(p):
    return os.path.normcase(os.path.abspath(str(p)))


def _lock(fd, take):
    """Take (without waiting) or let go of the OS lock on fd. True when done; False while another holder has it."""
    if host.WINDOWS:
        os.lseek(fd, LOCK_AT, os.SEEK_SET)
    try:
        (host.lock_byte if take else host.unlock_byte)(fd)
        return True
    except OSError as ex:
        if take and ex.errno in _BUSY:
            return False
        raise


def _take(p, note):
    """True when this thread now holds p (again, when nested); False while another thread or process does."""
    key, me = _key(p), threading.get_ident()
    with _held_lock:
        h = _held.get(key)
        if h is not None:
            if h[0] != me:
                return False            # another thread of this process: wait like anyone else
            h[1] += 1
            return True
        p.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(p), os.O_RDWR | os.O_CREAT, 0o644)
        try:
            if not _lock(fd, True):
                os.close(fd)
                return False
        except BaseException:
            os.close(fd)
            raise
        _held[key] = [me, 1, fd]
    if note is not None:
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            os.ftruncate(fd, 0)
            os.write(fd, json.dumps(note).encode('utf-8'))
        except OSError:
            pass                        # only words for a waiting video; the lock is what counts
    return True


def _let_go(p):
    key = _key(p)
    with _held_lock:
        h = _held[key]
        h[1] -= 1
        if h[1]:
            return
        del _held[key]
        fd = h[2]
        try:
            os.ftruncate(fd, 0)         # no note: nobody holds it
        except OSError:
            pass
        try:
            _lock(fd, False)
        except OSError:
            pass                        # closing lets go of it as well
        os.close(fd)


@contextlib.contextmanager
def file_lock(p, wait_s=WAIT_S, poll_s=POLL_S, on_wait=None, note=None, what=''):
    """Hold the OS lock on file p for the block; wait up to wait_s for another holder, then raise Busy."""
    p = Path(p)
    deadline = time.monotonic() + max(0, wait_s)
    while not _take(p, note):
        if time.monotonic() >= deadline:
            pid = _note_pid(p)
            who = f' (process {pid})' if pid and pid > 0 else ''
            raise Busy(f"{what or p.name}: another letitedit process{who} was still getting it after "
                       f"{_minutes(wait_s)}; nothing was started. Try again once it has finished.")
        if on_wait:
            on_wait()
        time.sleep(poll_s)
    try:
        yield
    finally:
        _let_go(p)


def _minutes(s):
    return f'{s / 60:.0f} min' if s >= 60 else f'{s:g} s'


def held(kind, name, wait_s=None, on_wait=None, what=''):
    from letitedit.core import first_use
    me = {'pid': os.getpid(), 'process_started': first_use._started(os.getpid()), 'kind': kind, 'name': name,
          'started': time.strftime('%Y-%m-%d %H:%M:%S')}
    return file_lock(path(kind, name), first_use.WAIT_S if wait_s is None else wait_s, first_use.POLL_S, on_wait, me,
                     what or name)


def _note_pid(p):
    try:
        return int(json.loads(Path(p).read_text(encoding='utf-8-sig'))['pid'])
    except (OSError, ValueError, KeyError, TypeError):
        return -1


def holds(p):
    """True when this process holds file p (any thread)."""
    with _held_lock:
        return _key(p) in _held


def holder(kind, name):
    """The pid of another process holding it (-1 while its note can't be read), or None: nobody, or this process."""
    p = path(kind, name)
    if holds(p) or not p.is_file():
        return None
    try:
        fd = os.open(str(p), os.O_RDWR)
    except OSError:
        return None
    try:
        if _lock(fd, True):             # free: let go at once
            _lock(fd, False)
            return None
    except OSError:
        return None
    finally:
        os.close(fd)
    return _note_pid(p)
