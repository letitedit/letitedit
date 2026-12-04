"""Resource limits for a single Windows code worker and its descendants."""
from __future__ import annotations

import contextlib
import ctypes
from ctypes import wintypes as wt
from dataclasses import dataclass
import io
import json
import os
import subprocess
import threading
import time


def enabled():
    return os.name == 'nt' and os.environ.get('LETITEDIT_WINDOWS_CODE_LIMITS') == '1'


MIB = 1 << 20
GIB = 1 << 30


@dataclass(frozen=True)
class Limits:
    processes: int
    process_bytes: int
    tree_bytes: int
    cpu_percent: int
    cpu_seconds: float
    wall_seconds: float
    output_bytes: int


# Concurrent programs (including the worker, and the starter program a venv's python.exe adds to each Python),
# aggregate CPU seconds, wall seconds, combined output MiB. Wall is never below the host's own limit for that route,
# and CPU is four processors for that long (the hard rate), so neither ends work the host would have let finish.
PROFILES = {'timeline': (8, 1200, 300, 1), 'graphic': (8, 28800, 7200, 2),
            'motion': (32, 14400, 3600, 4), 'blender': (12, 86400, 21600, 4)}
# How long programs may take to go after the worker ended (a model worker tied to it, a browser closing).
EXIT_GRACE_S = 1.0


def limits_for(profile, ram_bytes, cores, scale=1):
    processes, cpu, wall, output = PROFILES[profile]
    if type(scale) is not int or not 1 <= scale <= 2:
        scale = 1
    # The floor: numpy alone commits about 0.5 GiB on a 16-thread PC before a custom graphic draws anything.
    tree = max(2 * GIB, min(8 * GIB, ram_bytes // 4)) * scale
    if profile == 'motion':
        tree = 0  # Chromium's memory ceiling awaits a qualified render.
    rate = max(1, min(50, 400 // max(1, cores)))
    return Limits(processes * scale, tree // 2, tree, rate, cpu * scale, wall * scale, output * MIB * scale)


class WorkerLimit(RuntimeError):
    """A resource limit stopped the code worker."""


def _not_started(error):
    return WorkerLimit(f'Windows could not start the script with its limits ({error})')


class _Accounting(ctypes.Structure):
    _fields_ = [(n, ctypes.c_longlong) for n in ('user', 'kernel', 'period_user', 'period_kernel')] + [
        (n, wt.DWORD) for n in ('page_faults', 'total', 'active', 'terminated')]


class _CompletionPort(ctypes.Structure):
    _fields_ = [('key', ctypes.c_void_p), ('port', wt.HANDLE)]


class _CpuRate(ctypes.Structure):
    _fields_ = [('flags', wt.DWORD), ('rate', wt.DWORD)]


def _kernel():
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    handle, ptr, dword = wt.HANDLE, ctypes.c_void_p, wt.DWORD
    k.CreateIoCompletionPort.argtypes = [handle, handle, ctypes.c_size_t, dword]
    k.CreateIoCompletionPort.restype = handle
    k.GetQueuedCompletionStatus.argtypes = [handle, ctypes.POINTER(dword), ctypes.POINTER(ctypes.c_size_t),
                                             ctypes.POINTER(ptr), dword]
    k.SetInformationJobObject.argtypes = [handle, ctypes.c_int, ptr, dword]
    k.QueryInformationJobObject.argtypes = [handle, ctypes.c_int, ptr, dword, ptr]
    k.AssignProcessToJobObject.argtypes = [handle, handle]
    k.TerminateJobObject.argtypes = [handle, wt.UINT]
    k.OpenProcess.argtypes = [dword, wt.BOOL, dword]
    k.OpenProcess.restype = handle
    k.IsProcessInJob.argtypes = [handle, handle, ctypes.POINTER(wt.BOOL)]
    k.WaitForSingleObject.argtypes = [handle, dword]
    k.WaitForSingleObject.restype = dword
    k.CloseHandle.argtypes = [handle]
    return k


def _checked(ok):
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())
    return ok


class _Job:
    def __init__(self, stack, limits):
        from letitedit.core import render_lock
        self.limits = limits
        self.k = _kernel()
        self.handle = render_lock._new_job(breakaway=False, processes=limits.processes,
                                           process_bytes=limits.process_bytes, tree_bytes=limits.tree_bytes)
        stack.callback(self.k.CloseHandle, self.handle)
        self.port = _checked(self.k.CreateIoCompletionPort(wt.HANDLE(-1), None, 0, 1))
        stack.callback(self.k.CloseHandle, self.port)
        for kind, info in ((7, _CompletionPort(1, self.port)),   # AssociateCompletionPortInformation
                           (15, _CpuRate(0x1 | 0x4, limits.cpu_percent * 100))):  # ENABLE | HARD_CAP
            _checked(self.k.SetInformationJobObject(self.handle, kind, ctypes.byref(info), ctypes.sizeof(info)))

    def start(self, args, *, cwd, env, strict):
        from letitedit.core import render_lock
        # Preserve the tie that Popen would have applied, then add this leaf job before the single resume. A program
        # that can't be started at all (missing, too long a command) raises Popen's own OSError, as without limits.
        tie = True if strict else render_lock._tie_wanted(0)
        with render_lock._no_tie():
            proc = subprocess.Popen(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, close_fds=True,
                                    creationflags=subprocess.CREATE_NO_WINDOW | render_lock.CREATE_SUSPENDED)
        try:
            handle = int(proc._handle)
            if tie is not None:
                render_lock._assign(handle, strict=tie)
            _checked(self.k.AssignProcessToJobObject(self.handle, handle))
            render_lock.resume(proc)
        except OSError as e:
            render_lock._end_unstarted(proc)
            raise _not_started(e) from e
        except BaseException:
            render_lock._end_unstarted(proc)
            raise
        return proc

    def accounting(self):
        account = _Accounting()
        _checked(self.k.QueryInformationJobObject(self.handle, 1, ctypes.byref(account), ctypes.sizeof(account), None))
        return account

    def check_notifications(self):
        """Raise on a reported limit. True when the queue was drained."""
        message, key, pid = wt.DWORD(), ctypes.c_size_t(), ctypes.c_void_p()
        # Bounded even during rapid child turnover, so the deadline and CPU check get a turn.
        for _ in range(64):
            if not self.k.GetQueuedCompletionStatus(self.port, ctypes.byref(message), ctypes.byref(key),
                                                    ctypes.byref(pid), 0):
                if ctypes.get_last_error() == 258:  # WAIT_TIMEOUT, no message
                    return True
                raise ctypes.WinError(ctypes.get_last_error())
            if message.value == 3:  # JOB_OBJECT_MSG_ACTIVE_PROCESS_LIMIT
                raise WorkerLimit(f'the script started too many programs (limit {self.limits.processes} at once); '
                                  'run them one after another')
            if message.value in (9, 10):  # PROCESS_MEMORY_LIMIT / JOB_MEMORY_LIMIT
                single = message.value == 9
                size = self.limits.process_bytes if single else self.limits.tree_bytes
                scope = 'in one program' if single else 'across its programs'
                raise WorkerLimit(f'the script used more than {size // MIB} MiB {scope}; '
                                  'keep fewer or smaller pictures, frames and arrays at once')
        return False

    def end_tree(self):
        # Job accounting can reach zero while Windows is still releasing a terminated member's files.
        # Retain wait-only/query handles to the current members. Termination always targets the job itself.
        with contextlib.ExitStack() as stack:
            try:
                handles = self._member_handles(stack)
            finally:
                _checked(self.k.TerminateJobObject(self.handle, 1))
            until = time.monotonic() + 3
            for handle in handles:
                left_ms = max(0, int((until - time.monotonic()) * 1000))
                if self.k.WaitForSingleObject(handle, left_ms) != 0:
                    raise RuntimeError('Windows did not confirm that a script program stopped')
            while self.accounting().active:
                if time.monotonic() >= until:
                    raise RuntimeError('Windows did not confirm that all script programs stopped')
                time.sleep(0.01)

    def _member_handles(self, stack):
        class ProcessIds(ctypes.Structure):
            # Windows can include processes already exiting after an active-process refusal.
            _fields_ = [('assigned', wt.DWORD), ('count', wt.DWORD),
                        ('ids', ctypes.c_size_t * (self.limits.processes + 16))]

        members = ProcessIds()
        ok = self.k.QueryInformationJobObject(self.handle, 3, ctypes.byref(members), ctypes.sizeof(members), None)
        if not ok and ctypes.get_last_error() != 234:  # ERROR_MORE_DATA still returns the entries that fit.
            raise ctypes.WinError(ctypes.get_last_error())
        handles = []
        for pid in members.ids[:members.count]:
            handle = self.k.OpenProcess(0x00100000 | 0x1000, False, pid)  # SYNCHRONIZE | QUERY_LIMITED_INFORMATION
            if handle:
                stack.callback(self.k.CloseHandle, handle)
                belongs = wt.BOOL()
                if self.k.IsProcessInJob(handle, self.handle, ctypes.byref(belongs)) and belongs.value:
                    handles.append(handle)
        return handles


def _read_pipe(stream, data, remaining, log):
    """Read only already available bytes. A descendant holding a pipe cannot keep the parent waiting for EOF."""
    import _winapi
    import msvcrt
    try:
        available, _ = _winapi.PeekNamedPipe(msvcrt.get_osfhandle(stream.fileno()), 0)
    except BrokenPipeError:
        return 0
    if available:
        chunk = os.read(stream.fileno(), min(available, remaining + 1, 65536))
        data.extend(chunk)
        if log is not None:
            log.write(chunk[:remaining])
        return len(chunk)
    return 0


def _collect(job, proc, timeout, deadline, on_poll, log):
    limits = job.limits
    stdout, stderr = bytearray(), bytearray()
    root_exited = None
    next_callback = 0
    while True:
        job.check_notifications()
        root_done = proc.poll() is not None
        account = job.accounting()
        if (account.user + account.kernel) / 10_000_000 >= limits.cpu_seconds:
            raise WorkerLimit(f'the script used its {limits.cpu_seconds:g} seconds of CPU time; do less work in it')
        if time.monotonic() >= deadline:
            raise WorkerLimit(f'the script ran longer than {timeout:g} seconds; do less work in it')
        if on_poll and time.monotonic() >= next_callback:
            on_poll()
            next_callback = time.monotonic() + 0.25
        read = 0
        for stream, data in ((proc.stdout, stdout), (proc.stderr, stderr)):
            remaining = limits.output_bytes - len(stdout) - len(stderr)
            count = _read_pipe(stream, data, remaining, log)
            if count > remaining:
                raise WorkerLimit(f'the script printed more than {limits.output_bytes // 1024} KiB; print less')
            read += count
        # Check termination before draining. A final write between peeking the pipes and polling the root
        # must still be read on the next turn.
        if root_done:
            # Windows can still be accounting for a console host or an exiting root after its handle signals.
            if root_exited is None:
                root_exited = time.monotonic()
            if account.active and time.monotonic() - root_exited >= EXIT_GRACE_S:
                raise WorkerLimit('the script finished with another program still running; wait for each one it starts')
            if not account.active and not read and job.check_notifications():
                return subprocess.CompletedProcess(proc.args, proc.returncode, bytes(stdout), bytes(stderr))
        if not read:
            time.sleep(0.01)


def run(profile, args, *, timeout, cwd=None, env=None, strict=False, on_poll=None, log=None):
    """Run a guarded Windows worker. Returns bounded stdout and stderr as bytes. Call only when enabled()."""
    from letitedit.core import hardware
    ram, _ = hardware._ram()
    scale = hardware.settings(create=False).get('windows_code_limit_scale', 1)
    limits = limits_for(profile, int((ram or 4) * GIB), os.cpu_count() or 1, scale)
    return _run(args, limits, timeout=timeout, cwd=cwd, env=env, strict=strict, on_poll=on_poll, log=log)


def capture_text(profile, args, *, timeout, cwd=None, encoding=None, errors=None, stdin=None):
    """Normal subprocess.run text semantics for the two isolated-mode Python worker callers."""
    if not enabled():
        return subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding=encoding, errors=errors,
                              timeout=timeout, stdin=stdin, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    result = run(profile, args, timeout=timeout, cwd=cwd)
    return subprocess.CompletedProcess(args, result.returncode, text(result.stdout, encoding, errors),
                                       text(result.stderr, encoding, errors))


def text(data, encoding=None, errors=None):
    """Captured bytes as Popen's text mode reads them (every line ending becomes a newline)."""
    with io.TextIOWrapper(io.BytesIO(data), encoding=encoding, errors=errors) as stream:
        return stream.read()


def read_json(path, max_bytes, description):
    """Read a worker's result with a fixed allocation bound in the host process."""
    with path.open('rb') as stream:
        data = stream.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise WorkerLimit(f'the script returned more than {max_bytes // 1024} KiB of {description}')
    return json.loads(data.decode('utf-8-sig'))


def run_blender(args, log_path, *, timeout, on_poll=None):
    with log_path.open('wb') as log:
        return run('blender', [args[0], '-t', '4', *args[1:]], timeout=timeout, on_poll=on_poll, log=log)


def _run(args, limits, *, timeout, cwd=None, env=None, strict=False, on_poll=None, log=None):
    with contextlib.ExitStack() as stack:
        try:
            job = _Job(stack, limits)
        except OSError as e:
            raise _not_started(e) from e
        proc = job.start(args, cwd=cwd, env=env, strict=strict)
        # Never use Popen.__exit__'s unlimited wait if Windows fails a cleanup call. The job handle still
        # closes on that path, and its kill-on-close policy is independent of the explicit termination request.
        # A terminated job can report zero members before the root handle signals and releases its cwd.
        stack.callback(proc.wait, timeout=3)
        stack.callback(proc.stdout.close)
        stack.callback(proc.stderr.close)
        stack.callback(job.end_tree)
        timeout = min(timeout, limits.wall_seconds)
        deadline = time.monotonic() + timeout
        # A slow progress callback or log drive must not extend the worker's lifetime.
        timer = threading.Timer(timeout, job.k.TerminateJobObject, (job.handle, 1))
        timer.daemon = True
        timer.start()
        try:
            return _collect(job, proc, timeout, deadline, on_poll, log)
        finally:
            timer.cancel()
            timer.join()  # retire its handle use before the job can close
