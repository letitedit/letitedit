"""Trusted, single-threaded Linux setup process. Started with python -ISB, never imported by the editor."""
import ctypes as C
import errno
import fcntl
import json
import math
import os
from pathlib import Path
import resource
import signal
import struct
import sys

LIBC = C.CDLL(None, use_errno=True)
PR_SET_PDEATHSIG = 1
PR_SET_NO_NEW_PRIVS = 38
ALLOW = 0x7fff0000
ERRNO = 0x00050000

# Native x86-64 only. Default EPERM, including socket, IPC, process/thread creation,
# process control and metadata mutation. libseccomp rejects non-native architectures.
SYSCALLS = """
read write readv writev pread64 pwrite64 close lseek fstat stat lstat newfstatat statx
open openat access faccessat faccessat2 readlink readlinkat getdents64
ftruncate fsync fdatasync getcwd chdir umask
brk mmap mremap mprotect munmap madvise
rt_sigaction rt_sigprocmask rt_sigreturn sigaltstack
clock_gettime clock_nanosleep nanosleep gettimeofday time
getpid getppid gettid getuid geteuid getgid getegid getgroups
getrandom futex set_tid_address set_robust_list rseq arch_prctl
sched_getaffinity sched_yield uname sysinfo getrusage times
poll ppoll wait4 waitid select pselect6 dup dup2 dup3 execve exit exit_group
""".split()


def checked(rc):
    if rc < 0:
        err = C.get_errno()
        raise OSError(err, os.strerror(err))
    return rc


def seccomp(lib, export_fd=None):
    lib.seccomp_init.argtypes = [C.c_uint32]
    lib.seccomp_init.restype = C.c_void_p
    lib.seccomp_rule_add.argtypes = [C.c_void_p, C.c_uint32, C.c_int, C.c_uint]
    lib.seccomp_syscall_resolve_name.argtypes = [C.c_char_p]
    lib.seccomp_export_bpf.argtypes = [C.c_void_p, C.c_int]
    lib.seccomp_load.argtypes = [C.c_void_p]
    lib.seccomp_release.argtypes = [C.c_void_p]
    ctx = lib.seccomp_init(ERRNO | errno.EPERM)
    if not ctx:
        raise RuntimeError('seccomp initialization failed')
    try:
        for name in SYSCALLS:
            nr = lib.seccomp_syscall_resolve_name(name.encode('ascii'))
            if nr < 0 or lib.seccomp_rule_add(ctx, ALLOW, nr, 0) != 0:
                raise RuntimeError('seccomp rule unavailable: ' + name)
        # Common fd flag queries/updates. Other fcntl operations stay denied.
        class Comparison(C.Structure):
            _fields_ = [('arg', C.c_uint), ('op', C.c_uint), ('a', C.c_uint64), ('b', C.c_uint64)]
        lib.seccomp_rule_add_array.argtypes = [C.c_void_p, C.c_uint32, C.c_int, C.c_uint, C.POINTER(Comparison)]
        for command in (fcntl.F_GETFD, fcntl.F_SETFD, fcntl.F_GETFL):
            test = Comparison(1, 4, command, 0)  # SCMP_CMP_EQ
            nr = lib.seccomp_syscall_resolve_name(b'fcntl')
            if lib.seccomp_rule_add_array(ctx, ALLOW, nr, 1, C.byref(test)) != 0:
                raise RuntimeError('seccomp fcntl rule unavailable')
        rc = lib.seccomp_load(ctx) if export_fd is None else lib.seccomp_export_bpf(ctx, export_fd)
        if rc != 0:
            raise OSError(-rc, 'seccomp policy could not be installed')
    finally:
        lib.seccomp_release(ctx)


def compile_filter():
    fd = os.memfd_create('letitedit-seccomp')
    seccomp(C.CDLL('libseccomp.so.2'), fd)
    os.lseek(fd, 0, os.SEEK_SET)
    return fd


def seal_setup_fds():
    # Native libraries can open inheritable fds after Popen(close_fds=True).
    # x86-64 close_range(CLOSE_RANGE_CLOEXEC), across the original fd table,
    # including entries above the subsequently lowered worker limit.
    checked(LIBC.syscall(436, 3, C.c_uint(0xffffffff), 4))


def bubblewrap(job, root, env, fd):
    argv = [job['bwrap'], '--unshare-user', '--unshare-pid', '--unshare-net', '--unshare-ipc',
            '--unshare-uts', '--disable-userns', '--die-with-parent', '--new-session', '--cap-drop', 'ALL',
            '--hostname', 'letitedit-worker', '--clearenv', '--proc', '/proc', '--remount-ro', '/proc',
            '--dir', '/dev', '--ro-bind', '/dev/null', '/dev/null',
            '--size', '8388608', '--tmpfs', '/tmp', '--size', '8388608', '--tmpfs', env['HOME'],
            '--dir', '/out', '--ro-bind', str(root / 'inputs'), '/inputs',
            '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64']
    for path in job['runtime']:
        argv.extend(['--ro-bind', path, path])
    if job['output']:
        name = job['output']
        argv.extend(['--bind', str(root / 'out' / name), '/out/' + name])
    for key, value in env.items():
        argv.extend(['--setenv', key, value])
    seal_setup_fds()
    os.set_inheritable(fd, True)  # consumed by bwrap's --seccomp
    if job['mark_probe_start']:
        # The broker and the trusted probe compete for one kernel-buffered
        # byte. Once the broker takes it, even delayed setup cannot start a probe.
        permit = os.open(root / 'probe-permit', os.O_RDONLY | os.O_NONBLOCK)
        os.set_inheritable(permit, True)
        (root / 'bwrap-ready').touch(exist_ok=False)
        trampoline = (f'import os, sys; os.read({permit}, 1) == b"S" or sys.exit(125); '
                      f'os.close({permit}); os.execv(sys.argv[1], sys.argv[1:])')
        job['argv'] = [job['argv'][0], '-ISB', '-c', trampoline, *job['argv']]
    argv.extend(['--remount-ro', '/', '--chdir', '/out', '--seccomp', str(fd), '--', *job['argv']])
    os.execve(argv[0], argv, {})


def landlock(job, root, env):
    # Linux x86-64 syscall numbers (the parent rejects all other architectures).
    policy_lib = C.CDLL('libseccomp.so.2')  # Setup-only dependency, outside the guest projection.
    create, add, restrict = 444, 445, 446
    abi = checked(LIBC.syscall(create, None, 0, 1))
    if abi < 3:
        raise RuntimeError(f'Landlock ABI {abi} lacks writable-file truncation protection')
    # All filesystem rights through TRUNCATE, plus IOCTL_DEV on ABI 5+.
    fs_mask = (1 << (16 if abi >= 5 else 15)) - 1
    rules = struct.pack('=Q', fs_mask)
    if abi >= 4:
        rules += struct.pack('=Q', 3)  # handle bind/connect TCP, grant neither
    if abi >= 6:
        rules += struct.pack('=Q', 3)  # scope abstract Unix sockets and signals
    rules_fd = checked(LIBC.syscall(create, rules, len(rules), 0))
    execute, write_file, read_file, read_dir, truncate = 1, 2, 4, 8, 1 << 14

    def allow(path, rights):
        fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
        try:
            rule = struct.pack('=Qi', rights, fd)
            checked(LIBC.syscall(add, rules_fd, 1, rule, 0))
        finally:
            os.close(fd)

    try:
        for path in map(Path, job['runtime']):
            rights = read_file | (read_dir if path.is_dir() else 0)
            if path == Path(job['argv'][0]):
                rights |= execute
            allow(path, rights)
        # Python's importer lists the stdlib parent. File reads still require
        # an individual module grant, including below the adjacent site-packages.
        for path in job['list_dirs']:
            allow(path, read_dir)
        allow('/lib64/ld-linux-x86-64.so.2', execute | read_file)
        allow('/dev/null', read_file)
        allow(root / 'inputs', read_file | read_dir)
        for sub in ('home', 'tmp', 'out'):
            allow(root / sub, read_dir)
        if job['output']:
            allow(root / 'out' / job['output'], read_file | write_file | truncate)
        os.chdir(root / 'out')
        env.update(HOME=str(root / 'home'), TMPDIR=str(root / 'tmp'))
        checked(LIBC.syscall(restrict, rules_fd, 0))
    finally:
        os.close(rules_fd)
    seal_setup_fds()
    seccomp(policy_lib)
    os.execve(job['argv'][0], job['argv'], env)


def check_scope():
    entry = next(line[3:] for line in Path('/proc/self/cgroup').read_text().splitlines() if line.startswith('0::'))
    leaf = Path('/sys/fs/cgroup') / entry.lstrip('/')
    quota, period = (leaf / 'cpu.max').read_text().split()
    if (int((leaf / 'pids.max').read_text()) > 8 or int((leaf / 'memory.max').read_text()) > 768 << 20 or
            int((leaf / 'memory.swap.max').read_text()) != 0 or int(quota) > int(period)):
        raise RuntimeError('the worker scope did not apply its resource limits')


def main():
    job_file = Path(sys.argv[1])
    root = job_file.parent
    job = json.loads(job_file.read_text(encoding='utf-8-sig'))
    checked(LIBC.prctl(PR_SET_PDEATHSIG, signal.SIGKILL, 0, 0, 0))
    if os.getppid() != job['parent']:
        raise RuntimeError('sandbox lost its parent before startup')
    checked(LIBC.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0))
    # capset v3, pid 0: clear both 32-bit words of all three capability sets.
    header = struct.pack('=Ii', 0x20080522, 0)
    checked(LIBC.capset(header, bytes(24)))
    if job['scoped']:
        check_scope()
    filter_fd = compile_filter() if job['backend'] == 'bubblewrap' else None
    limits = {resource.RLIMIT_CORE: 0, resource.RLIMIT_NOFILE: 64,
              resource.RLIMIT_AS: 768 << 20, resource.RLIMIT_FSIZE: job['file_limit'],
              resource.RLIMIT_CPU: max(1, math.ceil(job['timeout']))}
    for kind, limit in limits.items():
        _, hard = resource.getrlimit(kind)
        if hard != resource.RLIM_INFINITY:
            limit = min(limit, hard)
        resource.prlimit(0, kind, (limit, limit))
    # A per-user install can project library files below /home. Keep the
    # worker's private home separate from those read-only mount ancestors.
    env = {'HOME': '/worker-home', 'TMPDIR': '/tmp', 'LANG': 'C.UTF-8', 'TZ': 'UTC', 'PATH': '/usr/bin'}
    if job['backend'] == 'bubblewrap':
        bubblewrap(job, root, env, filter_fd)
    if job['backend'] == 'landlock':
        landlock(job, root, env)
    raise RuntimeError('unknown sandbox backend')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        # The guest has no write grant to the broker's directory.
        try:
            Path(sys.argv[1]).with_name('setup-failed').touch(exist_ok=False)
        except OSError:
            pass
        print('sandbox setup failed:', error, file=sys.stderr)
        sys.exit(125)
