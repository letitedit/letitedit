"""Run one CPU-only Python worker under a probed Linux boundary. Job descriptions are host-owned."""
from __future__ import annotations

from collections import namedtuple
import contextlib
import functools
import json
import math
import os
from pathlib import Path
import platform
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time

MIB = 1024 * 1024
MAX_FILE = 16 * MIB
MAX_LOG = 64 * 1024
CHILD = Path(__file__).with_name('os_sandbox_child.py').resolve()
BWRAP = Path('/usr/bin/bwrap')
PYTHON = Path('/usr/bin/python3').resolve()


class SandboxError(ValueError):
    def __init__(self, kind, message):
        self.kind = kind
        super().__init__(f'{kind}: {message}')


def enabled():
    return os.environ.get('LETITEDIT_OS_SANDBOX') == '1'


def _leaf(name):
    if not name or name in ('.', '..') or len(os.fsencode(name)) > 200 or not all(
            c.isalnum() or c in ' ._$-' for c in name):
        raise ValueError('expected a single local file name')
    return name


def collect(directory, name, identity, limit=MAX_FILE):
    """Only open a pinned regular file. O_PATH inspects even a FIFO/device without activating it."""
    _leaf(name)
    parent = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        fd = os.open(name, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=parent)
        try:
            st = os.fstat(fd)
            if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or
                    (st.st_dev, st.st_ino) != identity or st.st_size > limit):
                raise SandboxError('invalid_output', 'the worker output was replaced or exceeded its limit')
            with open(f'/proc/self/fd/{fd}', 'rb') as stream:
                data = stream.read(limit + 1)
            if len(data) > limit:
                raise SandboxError('invalid_output', 'the worker output exceeded its limit')
            return data
        finally:
            os.close(fd)
    finally:
        os.close(parent)


def snapshot(path, *, linked_identity=None, expected_identity=None, limit=MAX_FILE):
    """Copy an already authorized, canonical absolute input. Never follow a replacement symlink."""
    path = Path(path)
    if not path.is_absolute() or '..' in path.parts or len(path.parts) < 2:
        raise ValueError('expected an authorized absolute file')
    parent = os.open('/', os.O_PATH | os.O_DIRECTORY)
    try:
        for component in path.parts[1:-1]:
            child = os.open(component, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            os.close(parent)
            parent = child
        fd = os.open(path.name, os.O_PATH | os.O_NOFOLLOW, dir_fd=parent)
        try:
            st = os.fstat(fd)
            if expected_identity is not None and (st.st_dev, st.st_ino) != expected_identity:
                raise ValueError('authorized input was replaced before staging')
            if linked_identity is not None and tuple(linked_identity) != (st.st_dev, st.st_ino):
                raise ValueError('the selected hardlinked input was replaced')
            if not stat.S_ISREG(st.st_mode) or (st.st_nlink > 1 and linked_identity is None) or st.st_size > limit:
                raise ValueError('input is linked, oversized, or not a regular file')
            with open(f'/proc/self/fd/{fd}', 'rb') as stream:
                data = stream.read(limit + 1)
            if len(data) > limit:
                raise ValueError('input exceeded the worker limit')
            return data
        finally:
            os.close(fd)
    finally:
        os.close(parent)


# Each backend receives the same file grants. The managed guest executes the
# versioned base binary with -I and -S, never the venv's site initialization.
_Runtime = namedtuple('_Runtime', 'python paths packages graphic_libs list_dirs')


def _runtime():
    if os.geteuid() == 0:
        raise SandboxError('sandbox_unavailable', 'the worker requires an unprivileged account')
    unavailable = SandboxError('sandbox_unavailable', 'this Python runtime has no qualified Linux layout')
    if platform.machine() != 'x86_64':
        raise unavailable
    python = Path(sys.executable).resolve()
    stdlib = Path(os.__file__).resolve().parent
    if python == PYTHON and sys.prefix == sys.base_prefix and stdlib.is_relative_to('/usr/lib'):
        paths = [python, stdlib, Path('/usr/lib/x86_64-linux-gnu'), Path('/usr/lib64')]
        runtime = _Runtime(python, paths, Path('/usr/lib/python3/dist-packages'), (), ())
    else:
        env = Path(sys.prefix).resolve()
        base = env.parent / 'python' / 'cpython-3.14.7-linux-x86_64-gnu'
        site = env / 'lib/python3.14/site-packages'
        if (sys.version_info[:3] != (3, 14, 7) or env.name != 'env' or
                not (env / 'letitedit-env.ok').is_file() or Path(sys.base_prefix).resolve() != base or
                python != base / 'bin/python3.14' or stdlib != base / 'lib/python3.14' or site.resolve() != site):
            raise unavailable
        # Exclude the base install's site-packages, command-line tools and
        # neighbouring product releases. Project stdlib modules at their original paths,
        # with the top-level bytecode cache (without it every worker recompiles the stdlib).
        paths = [python, *(path for path in sorted(stdlib.iterdir())
                           if not path.is_symlink() and
                           ((path.is_dir() and (path.name in sys.stdlib_module_names or path.name == '__pycache__')) or
                            (path.suffix == '.py' and path.stem in sys.stdlib_module_names)))]
        native = next((d for d in (Path('/usr/lib/x86_64-linux-gnu'), Path('/usr/lib64'))
                       if (d / 'libc.so.6').is_file()), None)
        if native is None:
            raise unavailable
        paths.append(Path('/usr/lib64/ld-linux-x86-64.so.2'))
        paths.extend(native / name for name in ('libc.so.6', 'libm.so.6', 'libpthread.so.0', 'libdl.so.2',
                                                 'libutil.so.1', 'librt.so.1'))
        runtime = _Runtime(python, paths, site, (native / 'libz.so.1', site / 'pillow.libs'), (stdlib,))
    if not all(path.exists() for path in runtime.paths):
        raise unavailable
    return runtime


_SCOPE = ['/usr/bin/systemd-run', '--user', '--scope', '--quiet', '-p', 'MemoryMax=768M',
          '-p', 'MemorySwapMax=0', '-p', 'TasksMax=8', '-p', 'CPUQuota=100%', '--']


def _scope_env():
    # Only the trusted systemd client talks to the user manager. The worker gets a fresh environment.
    return {'PATH': '/usr/bin', 'LANG': 'C.UTF-8', 'XDG_RUNTIME_DIR': f'/run/user/{os.getuid()}'}


_RETRY_SECONDS = 30


def _probe_cache(check):
    """Serialize a probe and cache its result. Transient results expire after a cooldown."""
    lock = threading.Lock()
    expires = 0
    value = None

    @functools.wraps(check)
    def cached():
        nonlocal value, expires
        with lock:
            if time.monotonic() >= expires:
                value, transient = check()
                expires = time.monotonic() + _RETRY_SECONDS if transient else math.inf
            return value

    def clear():
        nonlocal expires
        with lock:
            expires = 0

    def after_fork():
        nonlocal expires, lock
        lock = threading.Lock()
        expires = 0

    cached.cache_clear = clear
    if hasattr(os, 'register_at_fork'):
        os.register_at_fork(after_in_child=after_fork)
    return cached


@_probe_cache
def _scope():
    try:
        return subprocess.run([*_SCOPE, '/usr/bin/true'], cwd='/', env=_scope_env(), timeout=3,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, close_fds=True).returncode == 0, False
    except subprocess.TimeoutExpired:
        return False, True
    except OSError:
        return False, False


def _supervise(command, root, timeout):
    end = time.monotonic() + timeout
    p = subprocess.Popen(command, cwd=root, env=_scope_env(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, close_fds=True, start_new_session=True)
    streams = {p.stdout: bytearray(), p.stderr: bytearray()}
    try:
        with selectors.DefaultSelector() as selector:
            for stream in streams:
                selector.register(stream, selectors.EVENT_READ)
            total = 0
            while selector.get_map():
                remaining = end - time.monotonic()
                if remaining <= 0:
                    raise SandboxError('timeout', 'the worker reached its deadline')
                for key, _ in selector.select(remaining):
                    data = os.read(key.fd, 8192)
                    if not data:
                        selector.unregister(key.fileobj)
                        continue
                    total += len(data)
                    if total > MAX_LOG:
                        raise SandboxError('output_limit', 'worker stdout and stderr exceeded the byte limit')
                    streams[key.fileobj].extend(data)
        try:
            rc = p.wait(timeout=max(0, end - time.monotonic()))
        except subprocess.TimeoutExpired:
            raise SandboxError('timeout', 'the worker reached its deadline') from None
    except BaseException:
        # The setup leader may already have exited while a child still holds a
        # pipe. Kill the whole group before reaping the leader and inspecting the marker.
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.wait()
        raise
    finally:
        for stream in streams:
            stream.close()
    return rc, bytes(streams[p.stdout]), bytes(streams[p.stderr])


# The import graph for the two workers. Copy only shipped source files to the
# read-only input projection, never a live bridge directory or an installation root.
_PRODUCT_MODULES = {
    'graphic': {
        'core': 'host paths quiet_subprocess os_sandbox',
        'catalogs': 'fonts', 'looks': 'catalog learned_looks look_library look_migration look_settings style_pack',
        'pictures': 'graphics graphics_runner',
    },
    'timeline': {
        'core': 'host paths quiet_subprocess os_sandbox proc media render_lock engine_slots',
        'catalogs': 'fonts google_fonts', 'footage': 'speech',
        'timeline': 'adjust edit_code edit_effects edit_script edit_script_base edit_script_diff edit_script_project '
                    'edit_script_reading edit_script_transitions edit_sync made text_fonts timeline_model timeline_speech',
    },
}


def _stage_product(profile, inputs):
    package = CHILD.parents[1]
    dest = inputs / 'bridge' / 'letitedit'
    dest.mkdir(parents=True)
    shutil.copyfile(package / '__init__.py', dest / '__init__.py')
    for area, names in _PRODUCT_MODULES[profile].items():
        (dest / area).mkdir()
        for name in ['__init__', *names.split()]:
            shutil.copyfile(package / area / (name + '.py'), dest / area / (name + '.py'))


def _stage_worker(profile, inputs, runtime, paths):
    _stage_product(profile, inputs)
    modules = inputs / 'packages'
    modules.mkdir()
    for name in ('PIL', 'yaml') if profile == 'graphic' else ():
        path = runtime.packages / name
        if not path.is_dir() or path.is_symlink():
            raise SandboxError('sandbox_unavailable', f'the worker dependency {name} is unavailable')
        (modules / name).symlink_to(path)
        paths.append(path)
    if profile == 'graphic':
        for path in runtime.graphic_libs:
            if not path.exists() or (path.parent == runtime.packages and path.is_symlink()):
                raise SandboxError('sandbox_unavailable', f'the graphic library {path.name} is unavailable')
            paths.append(path)


def run_worker(profile, job, *, inputs=None, output, timeout, file_limit=MAX_FILE):
    scripts = {'graphic': 'pictures/graphics_runner.py', 'timeline': 'timeline/edit_code.py'}
    script = '../inputs/bridge/letitedit/' + scripts[profile]
    bootstrap = ("import runpy, sys; sys.path.insert(0, '../inputs/packages'); "
                 "del sys.argv[0]; runpy.run_path(sys.argv[0], run_name='__main__')")
    assets = dict(inputs or {})
    assets['job.json'] = json.dumps(job).encode()
    return run(['-S', '-c', bootstrap, script, '../inputs/job.json'], inputs=assets, output=output,
               timeout=timeout, file_limit=file_limit, profile=profile)


def _launch(backend, args, inputs, output, timeout, runtime, file_limit, profile=None, *, mark_probe_start=False):
    with tempfile.TemporaryDirectory(prefix='letitedit-worker-') as d, contextlib.ExitStack() as stack:
        root = Path(d)
        for sub in ('inputs', 'out', 'tmp', 'home'):
            (root / sub).mkdir(mode=0o700)
        for name, contents in inputs.items():
            (root / 'inputs' / _leaf(name)).write_bytes(contents)
        paths = list(runtime.paths)
        if profile:
            _stage_worker(profile, root / 'inputs', runtime, paths)
        identity = None
        if output:
            path = root / 'out' / _leaf(output)
            # Keep the inode alive until collection. A removed file's number may
            # otherwise be reused. The worker inherits no descriptor for this handle.
            handle = stack.enter_context(path.open('xb'))
            st = os.fstat(handle.fileno())
            identity = (st.st_dev, st.st_ino)
        scoped = _scope()
        job = dict(backend=backend, bwrap=str(BWRAP), mark_probe_start=mark_probe_start,
                   parent=os.getpid(), scoped=scoped, argv=[str(runtime.python), '-ISB', *args],
                   runtime=list(map(str, paths)), list_dirs=list(map(str, runtime.list_dirs)),
                   output=output, timeout=timeout, file_limit=file_limit)
        spec = root / 'launch.json'
        spec.write_text(json.dumps(job), encoding='utf-8')
        command = [str(runtime.python), '-ISB', str(CHILD), str(spec)]
        permit = None
        if mark_probe_start:
            fifo = root / 'probe-permit'
            os.mkfifo(fifo, 0o600)
            permit = os.open(fifo, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
            stack.callback(os.close, permit)
            os.write(permit, b'S')
        error = None
        try:
            rc, stdout, stderr = _supervise((_SCOPE if scoped else []) + command, root, timeout)
            if rc:
                kind = 'sandbox_unavailable' if (root / 'setup-failed').exists() else 'worker_failed'
                error = SandboxError(kind, stderr.decode(errors='replace')[-3000:] or f'worker exit {rc}')
        except SandboxError as failure:
            error = failure
        if permit is not None:
            # A single nonblocking read both checks and revokes permission.
            # No observation of stderr, exit code or process liveness can race a late start.
            try:
                never_started = os.read(permit, 1) == b'S'
            except BlockingIOError:
                never_started = False
            if never_started and (root / 'bwrap-ready').is_file():
                kind = 'namespace_timeout' if error and error.kind == 'timeout' else 'namespace_unavailable'
                raise SandboxError(kind, f'bubblewrap did not start its probe ({error or "launcher exited"})') from error
            if never_started and error is None:
                raise SandboxError('sandbox_unavailable', 'trusted setup did not reach bubblewrap')
        if error is not None:
            raise error
        return {'stdout': stdout, 'output': collect(root / 'out', output, identity, file_limit) if output else None,
                'backend': backend}


def _probe_backend(backend):
    runtime = _runtime()
    if backend == 'bubblewrap' and not BWRAP.is_file():
        raise SandboxError('namespace_unavailable', 'bubblewrap is missing')
    marker = b'letitedit read-only canary'
    code = ("import errno, os\n"
            "from pathlib import Path\n"
            "for fd in range(3, 64):\n"
            "    try: os.fstat(fd)\n"
            "    except OSError as e: assert e.errno == errno.EBADF\n"
            "    else: raise RuntimeError('unexpected descriptor at worker startup')\n"
            "assert Path('../inputs/check').read_bytes() == b'letitedit read-only canary'\n"
            "try: Path('../inputs/check').write_bytes(b'wrong')\n"
            "except OSError: pass\n"
            "else: raise RuntimeError('input is writable')\n"
            "try: Path('../launch.json').read_bytes()\n"
            "except (PermissionError, FileNotFoundError): pass\n"
            "else: raise RuntimeError('broker file is visible')\n"
            "Path('answer').write_bytes(b'ok')\n"
            "import socket\n"
            "try: socket.socket()\n"
            "except PermissionError: pass\n"
            "else: raise RuntimeError('socket policy missing')\n")
    if backend == 'bubblewrap':
        names = ('user', 'pid', 'net', 'ipc', 'uts', 'mnt')
        namespaces = {name: os.readlink('/proc/self/ns/' + name) for name in names}
        code += ("import os\n"
                 f"assert all(os.readlink('/proc/self/ns/' + n) != host for n, host in {namespaces!r}.items())\n"
                 "status = Path('/proc/self/status').read_text().splitlines()\n"
                 "assert any(s.split() == ['NoNewPrivs:', '1'] for s in status)\n"
                 "assert any(s.startswith('CapEff:') and int(s.split()[1], 16) == 0 for s in status)\n")
    res = _launch(backend, ['-c', code], {'check': marker}, 'answer', 5, runtime, MAX_FILE,
                  mark_probe_start=(backend == 'bubblewrap'))
    if res['output'] != b'ok':
        raise SandboxError('invalid_probe', 'the isolated worker returned an unexpected probe result')


@_probe_cache
def _capability():
    kernel = platform.release()
    if not sys.platform.startswith('linux'):
        return (None, kernel, 'not available here'), False
    try:
        _probe_backend('bubblewrap')
        return ('bubblewrap', kernel, 'isolated worker probe passed'), False
    except (OSError, SandboxError) as error:
        primary = str(error)
        transient = isinstance(error, SandboxError) and error.kind in ('timeout', 'namespace_timeout')
        if not isinstance(error, SandboxError) or error.kind not in ('namespace_unavailable', 'namespace_timeout'):
            return (None, kernel, primary), transient
    try:
        _probe_backend('landlock')
    except (OSError, SandboxError) as error:
        transient = transient or (isinstance(error, SandboxError) and error.kind == 'timeout')
        return (None, kernel, f'{primary.strip()}. Landlock probe failed: {error}'), transient
    return ('landlock', kernel, primary.strip()), transient


def probe():
    backend, kernel, reason = _capability()
    limits = ('systemd scope + prlimit' if _scope() else 'prlimit') if backend else None
    return {'backend': backend or 'sandbox_unavailable', 'kernel': kernel, 'reason': reason, 'limits': limits}


def require_backend():
    info = probe()
    if info['backend'] == 'sandbox_unavailable':
        raise SandboxError('sandbox_unavailable', 'The isolated worker is unavailable. '
                           'Check letitedit_status for the Linux sandbox details. ' + info['reason'])
    return info['backend']


def run(args, *, inputs=None, output=None, timeout=30, file_limit=MAX_FILE, profile=None):
    """Python argv (after -I -B), staged byte inputs at ../inputs, one named output in cwd."""
    backend = require_backend()
    inputs = inputs or {}
    if (not 0 < file_limit <= MAX_FILE or not math.isfinite(timeout) or not 0 < timeout <= 3600 or
            len(inputs) > 32 or sum(len(v) for v in inputs.values()) > MAX_FILE):
        raise ValueError('worker job exceeds its bounded profile')
    return _launch(backend, args, inputs, output, timeout, _runtime(), file_limit, profile)
