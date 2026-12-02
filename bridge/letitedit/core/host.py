"""What differs between Windows and Linux, in one place. Modules ask here instead of testing os.name for these.

    WINDOWS, EXE ('.exe' or ''), exe(name)
    app_program(name, app=None)     one of letitedit's own programs (ffmpeg, ffprobe, melt, whisper-cli) in the app folder
    sibling(program, name)          the program of that name beside another
    engine_modules / engine_module / engine_data / engine_files(app)   the engine's files in the app folder
    on_network(path)                off Windows: is the path on a network filesystem (/proc/mounts)
    venv_python(folder)             a virtual environment's interpreter
    local_data(env, windows_default)  where letitedit keeps per-person data (%LOCALAPPDATA%, XDG data home)
    documents()                     the person's Documents folder
    system_font(name)               a system font file by its Windows name (the metric-matched Linux one there)
    user_fonts()                    where a font the person installs for themselves goes
    path_key(path)                  a path as a key, letter case folded only where Windows ignores it
    lock_byte(file) / unlock_byte(file)   a non-blocking exclusive lock between processes (OSError while held)
    memory_free(), memory_total()   free and total memory from /proc/meminfo (off Windows)
    process_table(), process_stamp(pid), process_started(pid), process_image(pid), command_line(pid), parent_pids(pid),
    kill_tree(pid)                  processes, from /proc off Windows (the Windows callers keep their own calls)
    watch_child(pid)                off Windows: end a child (and what it started) when this process ends
    local_socket(name)              where Qt's local server of that name listens off Windows
    windows_only(feature)           the plain words for a feature that needs Windows

Windows answers are what the code did before this module existed. Only the standard library is imported here: the lock's
launchers and the child watcher run this file on their own.
"""
from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import sys
import threading
from pathlib import Path

WINDOWS = os.name == 'nt'
EXE = '.exe' if WINDOWS else ''
NETWORK_FILESYSTEMS = ('nfs', 'nfs4', 'cifs', 'smb3', 'smbfs', 'fuse.sshfs', 'fuse.rclone', '9p', 'ceph')


def exe(name):
    """A program's file name here: name.exe on Windows."""
    return name + EXE


def windows_only(feature):
    """'<feature> needs Windows; it is not available on this system yet.'"""
    return f'{feature} needs Windows; it is not available on this system yet.'


# ------------------------------------------------------------------ programs

def app_program(name, app=None):
    """The program `name` of the app folder `app` (default: install root\\app). Windows: <app>\\<name>.exe. Elsewhere
    <app>/<name> (the wrapper script that sets the library and engine folders; never <app>/bin directly), else the one on
    PATH (the system's own), else <app>/<name>, which names what is missing."""
    if app is None:
        from letitedit.core import paths
        app = os.path.join(paths.install_root(), 'app')
    app = Path(app)
    if WINDOWS:
        return app / f'{name}.exe'
    if (app / name).is_file():
        return app / name
    found = shutil.which(name)
    return Path(found) if found else app / name


def path_key(path):
    """A path as a key two spellings of one file share: letter case folded where the file system ignores it (Windows)."""
    text = str(path)
    return text.casefold() if WINDOWS else text


def sibling(program, name):
    """The program `name` in the folder of `program`, as a str written like `program` (its own separators kept)."""
    text = str(program)
    return text[:len(text) - len(os.path.basename(text))] + exe(name)


def engine_modules(app):
    """The folder of the engine's (MLT's) modules in the app folder: lib\\mlt; on Linux lib/mlt-7."""
    return Path(app) / 'lib' / ('mlt' if WINDOWS else 'mlt-7')


def engine_module(app, name):
    """One engine module by its Windows file name ('libmltqt6.dll'; on Linux lib/mlt-7/libmltqt6.so)."""
    return engine_modules(app) / (name if WINDOWS else os.path.splitext(name)[0] + '.so')


def engine_data(app):
    """The engine's data folder (service descriptions, profiles, presets): share\\mlt; on Linux share/mlt-7."""
    return Path(app) / 'share' / ('mlt' if WINDOWS else 'mlt-7')


def engine_files(app):
    """(modules, libraries): the files of the app folder that make a render what it is, besides melt itself. Windows: the
    engine's and the frei0r modules, and the DLLs beside melt. Linux: the same modules, the real melt and lib/*.so*."""
    app = Path(app)
    suffix = '*.dll' if WINDOWS else '*.so'
    modules = sorted(engine_modules(app).glob(suffix)) + sorted((app / 'lib' / 'frei0r-1').glob(suffix))
    if WINDOWS:
        return modules, list(app.glob('*.dll'))
    return modules, [p for p in (app / 'bin' / 'melt', *sorted((app / 'lib').glob('*.so*'))) if p.is_file()]


def on_network(path, mounts='/proc/mounts'):
    """Off Windows: is `path` (resolved) on a network filesystem (NFS, SMB, a remote FUSE mount)? False when unknown."""
    text = str(path)
    best, kind = '', ''
    try:
        with open(mounts, encoding='utf-8', errors='replace') as rows:
            for row in rows:
                parts = row.split()
                if len(parts) < 3:
                    continue
                point = parts[1].replace(chr(92) + '040', ' ')
                if len(point) >= len(best) and (text == point or text.startswith(point.rstrip('/') + '/')):
                    best, kind = point, parts[2]
    except OSError:
        return False
    return kind in NETWORK_FILESYSTEMS


def venv_python(folder):
    """The interpreter of the virtual environment at `folder`."""
    return Path(folder) / ('Scripts' if WINDOWS else 'bin') / ('python.exe' if WINDOWS else 'python')


# ------------------------------------------------------------------ the person's folders

def local_data(env=None, windows_default=None):
    """The folder letitedit's per-person data goes under: %LOCALAPPDATA% when it is set (Windows, and any test or sandbox
    that sets it). Without it, Windows answers windows_default (a path, or a callable giving one, so the home folder is
    looked up only when needed; else the home folder), as each caller always did; other systems answer XDG_DATA_HOME,
    else ~/.local/share."""
    env = os.environ if env is None else env
    value = env.get('LOCALAPPDATA')
    if value:
        return Path(value)
    if WINDOWS:
        if callable(windows_default):
            windows_default = windows_default()
        return Path(windows_default) if windows_default is not None else Path.home()
    value = env.get('XDG_DATA_HOME')
    return Path(value) if value else Path.home() / '.local' / 'share'


def documents():
    """~/Documents; off Windows the XDG documents folder (XDG_DOCUMENTS_DIR, else user-dirs.dirs, as Qt reads it) when
    the person has one. (Windows' redirected Documents folder is looks.learned_looks's own question.)"""
    home = Path.home()
    if WINDOWS:
        return home / 'Documents'
    value = os.environ.get('XDG_DOCUMENTS_DIR')
    if not value:
        config = Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config') / 'user-dirs.dirs'
        try:
            for line in config.read_text(encoding='utf-8', errors='replace').splitlines():
                key, sep, text = line.strip().partition('=')
                if sep and key == 'XDG_DOCUMENTS_DIR':
                    value = text.strip().strip('"')
        except OSError:
            pass
    if value:
        value = value.replace('$HOME', str(home))
        if os.path.isabs(value) and Path(value) != home:
            return Path(value)
    return home / 'Documents'


# ------------------------------------------------------------------ fonts

def windows_fonts():
    return Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Fonts'


def uv_tool(name):
    """The folder of the person's own uv tool `name`: %APPDATA%\\uv\\tools\\<name>, elsewhere
    <XDG data>/uv/tools/<name>."""
    if WINDOWS:
        return os.path.join(os.environ.get('APPDATA', ''), 'uv', 'tools', name)
    data = os.environ.get('XDG_DATA_HOME') or str(Path.home() / '.local' / 'share')
    return os.path.join(data, 'uv', 'tools', name)


def user_fonts(env=None):
    """The person's own fonts folder: %LOCALAPPDATA%\\Microsoft\\Windows\\Fonts; elsewhere <data>/fonts
    (~/.local/share/fonts), which fontconfig reads."""
    env = os.environ if env is None else env
    if WINDOWS:
        return Path(env.get('LOCALAPPDATA', '')) / 'Microsoft' / 'Windows' / 'Fonts'
    return local_data(env) / 'fonts'


def font_folders():
    """Where the system's and the person's installed fonts are, off Windows."""
    return [Path('/usr/share/fonts'), Path('/usr/local/share/fonts'), user_fonts(), Path.home() / '.fonts']


# the Windows fonts the tools draw labels with, and what stands in for each: Liberation Sans has Arial's widths
_FONT_STAND_INS = {
    'arial.ttf': ('LiberationSans-Regular.ttf', 'DejaVuSans.ttf'),
    'arialbd.ttf': ('LiberationSans-Bold.ttf', 'DejaVuSans-Bold.ttf'),
    'segoeui.ttf': ('DejaVuSans.ttf', 'LiberationSans-Regular.ttf'),
    'segoeuib.ttf': ('DejaVuSans-Bold.ttf', 'LiberationSans-Bold.ttf'),
    'seguiemj.ttf': ('NotoColorEmoji.ttf',),
    'consola.ttf': ('DejaVuSansMono.ttf', 'LiberationMono-Regular.ttf'),
    'consolab.ttf': ('DejaVuSansMono-Bold.ttf', 'LiberationMono-Bold.ttf'),
}
_FONT_FILES = {}


def system_font(name):
    """The path of the system font Windows calls `name` ('arial.ttf', 'arialbd.ttf', 'segoeui.ttf' ...): Windows' own
    Fonts folder; elsewhere the first installed stand-in, else a font of that name, else the path it would have had (so
    the caller's own handling of a missing font applies)."""
    if WINDOWS:
        return windows_fonts() / name
    if not _FONT_FILES:
        for folder in font_folders():
            if folder.is_dir():
                for path in sorted(folder.rglob('*')):
                    if path.suffix.lower() in ('.ttf', '.otf', '.ttc'):
                        _FONT_FILES.setdefault(path.name.lower(), path)
    for wanted in (name, *_FONT_STAND_INS.get(name.lower(), ())):
        found = _FONT_FILES.get(wanted.lower())
        if found:
            return found
    return Path('/usr/share/fonts') / name


# ------------------------------------------------------------------ memory (off Windows: /proc/meminfo)

def _meminfo():
    try:
        with open('/proc/meminfo', 'rb') as fh:
            return {line.split(b':')[0].decode(): int(line.split()[1]) * 1024 for line in fh if b':' in line}
    except (OSError, ValueError, IndexError):
        return {}


def cpu_name():
    """Off Windows: the processor's name from /proc/cpuinfo, '' when it says none."""
    try:
        with open('/proc/cpuinfo', encoding='utf-8', errors='replace') as fh:
            return next((line.split(':', 1)[1].strip() for line in fh if line.startswith('model name')), '')
    except OSError:
        return ''


def memory_free():
    """(physical memory free, memory a program can still get: that plus free swap) in bytes, or (None, None)."""
    info = _meminfo()
    if 'MemAvailable' not in info:
        return None, None
    return info['MemAvailable'], info['MemAvailable'] + info.get('SwapFree', 0)


def memory_total():
    """Physical memory in bytes, or None."""
    return _meminfo().get('MemTotal')


# ------------------------------------------------------------------ locks between processes

def _descriptor(file):
    return file if isinstance(file, int) else file.fileno()


def lock_byte(file):
    """Take an exclusive lock on `file` (a file object or descriptor) without waiting; OSError while another holder has
    it. Windows locks the byte at the current position (the callers seek to it first); elsewhere the whole file."""
    if WINDOWS:
        import msvcrt
        msvcrt.locking(_descriptor(file), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(_descriptor(file), fcntl.LOCK_EX | fcntl.LOCK_NB)


def unlock_byte(file):
    """Let go of lock_byte's lock."""
    if WINDOWS:
        import msvcrt
        msvcrt.locking(_descriptor(file), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(_descriptor(file), fcntl.LOCK_UN)


# ------------------------------------------------------------------ processes (off Windows: /proc)

def _stat(pid):
    """(name, state, parent pid, session id, start time in clock ticks since boot) from /proc/<pid>/stat, or None."""
    try:
        with open(f'/proc/{int(pid)}/stat', 'rb') as fh:
            text = fh.read().decode('utf-8', 'replace')
    except (OSError, ValueError, TypeError):
        return None
    left, right = text.find('('), text.rfind(')')
    if left < 0 or right < 0:
        return None
    rest = text[right + 2:].split()
    try:
        return text[left + 1:right], rest[0], int(rest[1]), int(rest[3]), int(rest[19])
    except (IndexError, ValueError):
        return None


def process_table():
    """{pid: (parent pid, program name)} of the running processes, off Windows."""
    out = {}
    try:
        names = os.listdir('/proc')
    except OSError:
        return out
    for entry in names:
        if entry.isdigit():
            row = _stat(entry)
            if row and row[1] not in ('Z', 'X'):
                out[int(entry)] = (row[2], row[0])
    return out


def exited(pid):
    """True when /proc shows the process has exited and only waits to be collected (a zombie)."""
    row = _stat(pid)
    return bool(row) and row[1] in ('Z', 'X')


def process_stamp(pid):
    """The running process's start time in clock ticks since boot (an int: its identity beside its pid), or None."""
    row = _stat(pid)
    return None if row is None or row[1] in ('Z', 'X') else row[4]


def process_started(pid):
    """When the running process started, in seconds since the epoch, or None."""
    ticks = process_stamp(pid)
    if ticks is None:
        return None
    try:
        with open('/proc/stat', 'rb') as fh:
            boot = next(int(line.split()[1]) for line in fh if line.startswith(b'btime '))
    except (OSError, StopIteration, ValueError):
        return None
    return boot + ticks / os.sysconf('SC_CLK_TCK')


def process_image(pid):
    """The full path of the running process's program, or None (another user's, or gone)."""
    try:
        return os.readlink(f'/proc/{int(pid)}/exe')
    except (OSError, ValueError, TypeError):
        return None


def command_line(pid):
    """The process's arguments as a list, or [] (gone, or not readable)."""
    try:
        with open(f'/proc/{int(pid)}/cmdline', 'rb') as fh:
            data = fh.read()
    except (OSError, ValueError, TypeError):
        return []
    return [a.decode('utf-8', 'replace') for a in data.split(b'\0')[:-1]]


def parent_pids(pid):
    """`pid` and the processes above it, nearest first."""
    chain, current = [], int(pid)
    while current and current not in chain and len(chain) < 32:
        chain.append(current)
        row = _stat(current)
        current = row[2] if row else None
    return chain


def descendants(pid, own_sessions_escape=False):
    """The processes below `pid`. own_sessions_escape: leave out those that started a session of their own (the programs
    started on purpose to outlive whoever started them), with everything below them."""
    table = {}
    for entry, (parent, _name) in process_table().items():
        table.setdefault(parent, []).append(entry)
    found, frontier = [], [int(pid)]
    while frontier:
        for child in table.get(frontier.pop(), []):
            row = _stat(child)
            if child in found or row is None or (own_sessions_escape and row[3] == child):
                continue
            found.append(child)
            frontier.append(child)
    return found


def kill_tree(pid, own_sessions_escape=False, sig=None):
    """Off Windows: end a process and everything under it (SIGKILL). True when the process was there to signal."""
    sig = signal.SIGKILL if sig is None else sig
    below = descendants(pid, own_sessions_escape)
    done = False
    for target in (int(pid), *below):
        if target <= 1:
            continue
        try:
            os.kill(target, sig)
            done = done or target == int(pid)
        except OSError:
            pass
    return done


_WATCHER = None
_WATCHER_LOCK = threading.Lock()


_POPEN = subprocess.Popen     # the real one: a caller's stand-in for the program it starts never stands in for the watcher


def watch_child(pid, own_sessions_escape=False, group=None):
    """Off Windows: end the child `pid`, and what it started, when this process ends, however it ends (what a Windows job
    object does there). A small watcher process, started once, holds the read end of a pipe from this process; the pipe
    closing is this process ending. What the child starts stays tied after the child itself has ended: the watcher keeps
    a list of everything below it as it runs, and `group` (a process group the child leads, set up when it was started)
    is ended whole as well, which reaches what started and lost its parent between two looks. OSError when the watcher
    can't be told."""
    global _WATCHER
    stamp = process_stamp(pid)
    if stamp is None:
        return                                       # it has already ended
    with _WATCHER_LOCK:
        if _WATCHER is None or _WATCHER[0] != os.getpid() or _WATCHER[1].poll() is not None:
            proc = _POPEN([sys.executable, '-I', '-S', os.path.abspath(__file__), '--watch'],
                                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    start_new_session=True)
            _WATCHER = (os.getpid(), proc)
        pipe = _WATCHER[1].stdin
        pipe.write(f'{int(pid)} {stamp} {int(bool(own_sessions_escape))} {int(group or 0)}\n'.encode('ascii'))
        pipe.flush()


WATCH_EVERY_S = 0.2


def _group_members(group, since):
    """The running processes in process group `group` that started at or after clock tick `since`."""
    found = []
    try:
        names = os.listdir('/proc')
    except OSError:
        return found
    for entry in names:
        if not entry.isdigit():
            continue
        try:
            with open(f'/proc/{entry}/stat', 'rb') as fh:
                text = fh.read().decode('utf-8', 'replace')
            rest = text[text.rfind(')') + 2:].split()
            if rest[0] not in ('Z', 'X') and int(rest[2]) == group and int(rest[19]) >= since:
                found.append(int(entry))
        except (OSError, IndexError, ValueError):
            continue
    return found


def _watch(stream):
    """The watcher's whole work: remember each child told of and, while this runs, everything below it (each with its
    start time, so a reused pid is never taken for it); when the pipe closes, end those still running, and the process
    groups the strictly tied children lead."""
    tracked = {}                 # pid -> (start stamp, escape)
    groups = {}                  # process group -> the start stamp of the child that leads it
    lines = []
    done = threading.Event()

    def read():
        for line in stream:
            lines.append(line)
        done.set()

    threading.Thread(target=read, daemon=True).start()
    while True:
        finished = done.wait(WATCH_EVERY_S)
        while lines:
            try:
                pid, stamp, escape, *rest = (int(x) for x in lines.pop(0).split())
            except ValueError:
                continue
            tracked[pid] = (stamp, bool(escape))
            if rest and rest[0] > 0:
                groups[rest[0]] = stamp
        tracked = {p: row for p, row in tracked.items() if process_stamp(p) == row[0]}
        for pid, (_stamp, escape) in list(tracked.items()):
            for below in descendants(pid, own_sessions_escape=escape):
                seen = process_stamp(below)
                if seen is not None and below not in tracked:
                    tracked[below] = (seen, escape)
        groups = {g: since for g, since in groups.items() if g in tracked or _group_members(g, since)}
        if finished:
            break
    for pid, (stamp, escape) in tracked.items():
        if process_stamp(pid) == stamp:
            kill_tree(pid, own_sessions_escape=escape)
    for group, since in groups.items():
        if _group_members(group, since):
            with contextlib.suppress(OSError):
                os.killpg(group, signal.SIGKILL)


# ------------------------------------------------------------------ the editor's local socket

def local_socket(name):
    """Where a Qt local server named `name` listens off Windows: the name itself when it is a path, else in Qt's temp
    folder (TMPDIR, else /tmp)."""
    if name.startswith('/'):
        return name
    return os.path.join(os.environ.get('TMPDIR') or '/tmp', name)


if __name__ == '__main__' and sys.argv[1:] == ['--watch']:
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    _watch(sys.stdin.buffer)
