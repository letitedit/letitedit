"""What differs between Windows, Linux and macOS, in one place. Modules ask here instead of testing os.name for these.

    WINDOWS, MAC, EXE ('.exe' or ''), exe(name)
    app_program(name, app=None)     one of letitedit's own programs (ffmpeg, ffprobe, melt, whisper-cli) in the app folder
    own_program(name, app), program_folder(app), editor_program(app)   where the app's own programs are (macOS: inside
                                    <app>/letitedit.app/Contents/MacOS)
    sibling(program, name)          the program of that name beside another
    engine_modules / engine_module / engine_data / engine_files(app)   the engine's files in the app folder
    engine_plugins(app, kind), engine_library(app, name), editor_data(app), font_config(app)   more of its files
    on_network(path)                off Windows: is the path on a network filesystem (/proc/mounts; macOS: statfs)
    venv_python(folder)             a virtual environment's interpreter
    local_data(env, windows_default)  where letitedit keeps per-person data (%LOCALAPPDATA%, XDG data home, macOS's
                                    Application Support)
    new_video_runs(env)             where New video's AI starts (outside the default install on every system)
    documents()                     the person's Documents folder
    videos_folder(), projects_base()   ~/Videos and the folder letitedit's own folder of the person's work sits in
                                    (Documents); macOS ~/Movies for both
    system_font(name)               a system font file by its Windows name (the metric-matched Linux one there, the
                                    Mac's own)
    font_by_name(name)              what to give Pillow to load a system font by its Windows name
    user_fonts()                    where a font the person installs for themselves goes
    path_key(path)                  a path as a key, letter case folded only where Windows ignores it
    lock_byte(file) / unlock_byte(file)   a non-blocking exclusive lock between processes (OSError while held)
    memory_free(), memory_total()   free and total memory (off Windows: /proc/meminfo; macOS: the kernel's counts)
    cpu_features()                  the processor's kind and its AVX, AVX2, FMA and AVX-512 (None where not known)
    pids(), process_table(), process_stamp(pid), process_started(pid), process_image(pid), process_name(pid),
    command_line(pid), parent_pids(pid), process_exists(pid), kill_tree(pid)
                                    processes, from /proc on Linux and libproc/sysctl on macOS (the Windows callers keep
                                    their own calls)
    watch_child(pid)                off Windows: end a child (and what it started) when this process ends
    watch_file(path)                wait for writes or replacement, including atomic renames
    local_socket(name)              where Qt's local server of that name listens off Windows
    socket_too_long(path)           the plain words when a socket path is longer than the system takes, else None
    windows_only(feature)           the plain words for a feature that needs Windows
    system_name(), for_system(entry)  'windows', 'linux' or 'macos'; a pinned download or recipe as this system's

Windows answers are what the code did before this module existed. MAC is checked only after WINDOWS, so a test that
stands in for another system patches both. Only the standard library is imported here: the lock's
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
import time
from pathlib import Path

WINDOWS = os.name == 'nt'
MAC = sys.platform == 'darwin'
EXE = '.exe' if WINDOWS else ''
NETWORK_FILESYSTEMS = ('nfs', 'nfs4', 'cifs', 'smb3', 'smbfs', 'fuse.sshfs', 'fuse.rclone', '9p', 'ceph')


def exe(name):
    """A program's file name here: name.exe on Windows."""
    return name + EXE


def windows_only(feature):
    """'<feature> needs Windows; it is not available on this system yet.'"""
    return f'{feature} needs Windows; it is not available on this system yet.'


# ------------------------------------------------------------------ per-system downloads

SYSTEM_BLOCKS = ('linux', 'macos')


def system_name():
    """'windows', 'linux' or 'macos'."""
    return 'windows' if WINDOWS else 'macos' if MAC else 'linux'


def for_system(entry):
    """A pinned download (a model-list entry, a program's pin) as this system's: its Windows fields with this system's
    block ('linux' or 'macos') over them, the blocks left out. None on macOS for an entry that has a build of its own
    per system (a 'linux' block) and none for the Mac: another system's program is never the answer."""
    if WINDOWS:
        return entry
    name = system_name()
    if name == 'macos' and 'linux' in entry and not isinstance(entry.get('macos'), dict):
        return None
    base = {k: v for k, v in entry.items() if k not in SYSTEM_BLOCKS}
    return {**base, **(entry.get(name) or {})}


# ------------------------------------------------------------------ programs

def _mac_contents(app):
    """The macOS bundle's Contents folder for an app folder (release/macos/LAYOUT.md: <root>/app/letitedit.app), also
    when `app` is the bundle itself or its Contents/MacOS, which is what the editor hands its helpers."""
    app = Path(app)
    if app.name == 'MacOS' and app.parent.name == 'Contents':
        return app.parent
    return app / 'Contents' if app.suffix == '.app' else app / 'letitedit.app' / 'Contents'


def program_folder(app):
    """The folder of the app folder's programs: the folder itself; on macOS the bundle's Contents/MacOS."""
    return _mac_contents(app) / 'MacOS' if MAC and not WINDOWS else Path(app)


def own_program(name, app):
    """The app folder's own program `name`, whether or not it is there. macOS: in the bundle; a program put straight in
    the app folder (a test's stand-in) counts when it is there."""
    if WINDOWS:
        return Path(app) / f'{name}.exe'
    own = program_folder(app) / name
    if MAC and not own.is_file() and (Path(app) / name).is_file():
        return Path(app) / name
    return own


def editor_program(app):
    """The editor itself: app\\letitedit.exe, app/letitedit, or the macOS bundle's Contents/MacOS/letitedit."""
    return own_program('letitedit', app)


def app_program(name, app=None):
    """The program `name` of the app folder `app` (default: install root\\app). Windows: <app>\\<name>.exe. Linux
    <app>/<name> (the wrapper script that sets the library and engine folders; never <app>/bin directly), macOS the
    bundle's own program; else the one on PATH (the system's own), else the app's, which names what is missing."""
    if app is None:
        from letitedit.core import paths
        app = os.path.join(paths.install_root(), 'app')
    app = Path(app)
    if WINDOWS:
        return app / f'{name}.exe'
    own = own_program(name, app)
    if own.is_file():
        return own
    found = shutil.which(name)
    return Path(found) if found else own


def path_key(path):
    """A path as a key two spellings of one file share: letter case folded where the file system ignores it (Windows,
    and a Mac's disk as it comes)."""
    text = str(path)
    return text.casefold() if WINDOWS or MAC else text


def sibling(program, name):
    """The program `name` in the folder of `program`, as a str written like `program` (its own separators kept)."""
    text = str(program)
    return text[:len(text) - len(os.path.basename(text))] + exe(name)


def engine_modules(app):
    """The folder of the engine's (MLT's) modules in the app folder: lib\\mlt; on Linux lib/mlt-7; on macOS the
    bundle's PlugIns/mlt."""
    if MAC and not WINDOWS:
        return _mac_contents(app) / 'PlugIns' / 'mlt'
    return Path(app) / 'lib' / ('mlt' if WINDOWS else 'mlt-7')


def engine_module(app, name):
    """One engine module by its Windows file name ('libmltqt6.dll'; elsewhere libmltqt6.so in engine_modules)."""
    return engine_modules(app) / (name if WINDOWS else os.path.splitext(name)[0] + '.so')


def engine_data(app):
    """The engine's data folder (service descriptions, profiles, presets): share\\mlt; on Linux share/mlt-7; on macOS
    the bundle's Resources/mlt."""
    if MAC and not WINDOWS:
        return _mac_contents(app) / 'Resources' / 'mlt'
    return Path(app) / 'share' / ('mlt' if WINDOWS else 'mlt-7')


def engine_plugins(app, kind):
    """The effect plugins of one kind ('frei0r-1', 'ladspa'): lib\\<kind>; on macOS the bundle's PlugIns/<kind>."""
    if MAC and not WINDOWS:
        return _mac_contents(app) / 'PlugIns' / kind
    return Path(app) / 'lib' / kind


def engine_library(app, name):
    """One of FFmpeg's libraries ('avfilter-12.dll' on Windows; elsewhere by the name before the dash): Linux
    lib/lib<name>.so, macOS the bundle's Frameworks/lib<name>*.dylib."""
    app = Path(app)
    if WINDOWS:
        return app / name
    stem = 'lib' + os.path.splitext(name)[0].split('-')[0]
    if MAC:
        folder = _mac_contents(app) / 'Frameworks'
        return next(iter(sorted(folder.glob(stem + '*.dylib'))), folder / (stem + '.dylib'))
    return app / 'lib' / (stem + '.so')


def editor_data(app):
    """The editor's own run-time files (qml/, translations/): share\\shotcut; on macOS the bundle's Resources/shotcut."""
    if MAC and not WINDOWS:
        return _mac_contents(app) / 'Resources' / 'shotcut'
    return Path(app) / 'share' / 'shotcut'


def font_config(app):
    """The Fontconfig configuration the macOS bundle's ffmpeg needs to find fonts by name, when it is there; else None
    (Windows and Linux need nothing set here)."""
    if not MAC or WINDOWS:
        return None
    path = _mac_contents(app) / 'Resources' / 'fonts' / 'fonts.conf'
    return path if path.is_file() else None


def engine_files(app):
    """(modules, libraries): the files of the app folder that make a render what it is, besides melt itself. Windows: the
    engine's and the frei0r modules, and the DLLs beside melt. Linux: the same modules, the real melt and lib/*.so*.
    macOS: the same modules, the bundle's melt and Frameworks/*.dylib."""
    app = Path(app)
    suffix = '*.dll' if WINDOWS else '*.so'
    modules = sorted(engine_modules(app).glob(suffix)) + sorted(engine_plugins(app, 'frei0r-1').glob(suffix))
    if WINDOWS:
        return modules, list(app.glob('*.dll'))
    if MAC:
        contents = _mac_contents(app)
        return modules, [p for p in (contents / 'MacOS' / 'melt', *sorted((contents / 'Frameworks').glob('*.dylib')))
                         if p.is_file()]
    return modules, [p for p in (app / 'bin' / 'melt', *sorted((app / 'lib').glob('*.so*'))) if p.is_file()]


def on_network(path, mounts=None):
    """Off Windows: is `path` (resolved) on a network filesystem (NFS, SMB, a remote FUSE mount)? False when unknown.
    macOS without a `mounts` table asks the system whether the path's volume is a local one."""
    if mounts is None:
        if MAC:
            return _mac_on_network(path)
        mounts = '/proc/mounts'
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
    looked up only when needed; else the home folder), as each caller always did; macOS answers
    ~/Library/Application Support; Linux answers XDG_DATA_HOME, else ~/.local/share."""
    env = os.environ if env is None else env
    value = env.get('LOCALAPPDATA')
    if value:
        return Path(value)
    if WINDOWS:
        if callable(windows_default):
            windows_default = windows_default()
        return Path(windows_default) if windows_default is not None else Path.home()
    if MAC:
        return Path.home() / 'Library' / 'Application Support'
    value = env.get('XDG_DATA_HOME')
    return Path(value) if value else Path.home() / '.local' / 'share'


def new_video_runs(env=None):
    """Where New video starts its AI, one folder per video. Windows: <local_data>\\letitedit\\new-video-runs (the
    install is in <local_data>\\Programs\\letitedit). macOS and Linux install into <local_data>/letitedit itself, and the
    session runner refuses an AI that would start inside letitedit's own folder, so there it is
    <local_data>/letitedit-new-video-runs, beside the install."""
    if WINDOWS:
        return local_data(env) / 'letitedit' / 'new-video-runs'
    return local_data(env) / 'letitedit-new-video-runs'


def documents():
    """~/Documents (Windows and macOS); on Linux the XDG documents folder (XDG_DOCUMENTS_DIR, else user-dirs.dirs, as
    Qt reads it) when the person has one. (Windows' redirected Documents folder is looks.learned_looks's own
    question.)"""
    home = Path.home()
    if WINDOWS or MAC:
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


def videos_folder():
    """~/Videos; macOS ~/Movies (a Mac has no Videos folder). The PC render lock sits in it."""
    return Path.home() / ('Movies' if MAC and not WINDOWS else 'Videos')


def projects_base():
    """The folder that holds the letitedit folder of the person's work (Projects, My Looks, My assets): Documents;
    macOS ~/Movies, which iCloud never syncs and macOS asks no permission for (the editor's own default is the same)."""
    return videos_folder() if MAC and not WINDOWS else documents()


# ------------------------------------------------------------------ fonts

def windows_fonts():
    return Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Fonts'


def uv_tool(name):
    """The folder of the person's own uv tool `name`: %APPDATA%\\uv\\tools\\<name>, elsewhere
    <XDG data>/uv/tools/<name>."""
    if WINDOWS:
        return os.path.join(os.environ.get('APPDATA', ''), 'uv', 'tools', name)
    data = os.environ.get('XDG_DATA_HOME') or str(Path.home() / '.local' / 'share')    # uv uses these on macOS too
    return os.path.join(data, 'uv', 'tools', name)


def user_fonts(env=None):
    """The person's own fonts folder: %LOCALAPPDATA%\\Microsoft\\Windows\\Fonts; macOS ~/Library/Fonts (a test or
    sandbox that points LOCALAPPDATA elsewhere keeps its fonts there); Linux <data>/fonts (~/.local/share/fonts),
    which fontconfig reads."""
    env = os.environ if env is None else env
    if WINDOWS:
        return Path(env.get('LOCALAPPDATA', '')) / 'Microsoft' / 'Windows' / 'Fonts'
    if MAC:
        library = Path.home() / 'Library'
        data = local_data(env)
        return library / 'Fonts' if data == library / 'Application Support' else data / 'Fonts'
    return local_data(env) / 'fonts'


def font_folders():
    """Where the system's and the person's installed fonts are, off Windows."""
    if MAC:
        return list(dict.fromkeys([Path('/System/Library/Fonts'), Path('/Library/Fonts'), user_fonts(),
                                   Path.home() / 'Library' / 'Fonts']))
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
# macOS: Arial ships with the system (under its Mac file names); Menlo stands in for Consolas, Apple's emoji for Segoe's
_MAC_STAND_INS = {
    'arialbd.ttf': ('Arial Bold.ttf', 'Helvetica.ttc'),
    'segoeui.ttf': ('Arial.ttf', 'Helvetica.ttc'),
    'segoeuib.ttf': ('Arial Bold.ttf', 'Helvetica.ttc'),
    'arial.ttf': ('Helvetica.ttc',),
    'dejavusans.ttf': ('Arial.ttf', 'Helvetica.ttc'),
    'seguiemj.ttf': ('Apple Color Emoji.ttc',),
    'consola.ttf': ('Menlo.ttc', 'Courier New.ttf'),
    'consolab.ttf': ('Courier New Bold.ttf', 'Menlo.ttc'),
}
_FONT_FILES = {}


def font_by_name(name):
    """What to give Pillow's ImageFont.truetype for the system font Windows calls `name`: the name itself (Windows and
    Linux search their font folders for it); on macOS, whose file names differ, the file's path."""
    return str(system_font(name)) if MAC and not WINDOWS else name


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
    stand_ins = _MAC_STAND_INS if MAC else _FONT_STAND_INS
    for wanted in (name, *stand_ins.get(name.lower(), ())):
        found = _FONT_FILES.get(wanted.lower())
        if found:
            return found
    return Path('/Library/Fonts' if MAC else '/usr/share/fonts') / name


# ------------------------------------------------------------------ macOS: the kernel's own calls (no /proc there)

_MAC_LIBRARY = None


def _libsystem():
    """libSystem with the signatures used here, loaded once (macOS only)."""
    global _MAC_LIBRARY
    if _MAC_LIBRARY is None:
        import ctypes
        lib = ctypes.CDLL('/usr/lib/libSystem.B.dylib', use_errno=True)
        c_int, c_uint32, c_uint64, c_void_p = ctypes.c_int, ctypes.c_uint32, ctypes.c_uint64, ctypes.c_void_p
        c_size_p = ctypes.POINTER(ctypes.c_size_t)
        lib.proc_pidinfo.argtypes = [c_int, c_int, c_uint64, c_void_p, c_int]
        lib.proc_listallpids.argtypes = [c_void_p, c_int]
        lib.proc_pidpath.argtypes = [c_int, c_void_p, c_uint32]
        lib.sysctl.argtypes = [ctypes.POINTER(c_int), c_uint32, c_void_p, c_size_p, c_void_p, ctypes.c_size_t]
        lib.sysctlbyname.argtypes = [ctypes.c_char_p, c_void_p, c_size_p, c_void_p, ctypes.c_size_t]
        lib.mach_host_self.restype = c_uint32
        lib.host_statistics64.argtypes = [c_uint32, c_int, c_void_p, ctypes.POINTER(c_uint32)]
        _MAC_LIBRARY = (lib, lib.mach_host_self())
    return _MAC_LIBRARY


# <sys/proc_info.h>: what proc_pidinfo answers. The long form (with the start time) only for the person's own processes;
# the short one for every process.
_PROC_PIDTBSDINFO, _PROC_PIDT_SHORTBSDINFO = 3, 13
_SZOMB, _SSTOP = 5, 4
_ESRCH = 3


_MAC_FORMS = {}


def _mac_form(short):
    """The ctypes shape of proc_bsdshortinfo (short) or proc_bsdinfo, built once."""
    if short not in _MAC_FORMS:
        import ctypes
        c_uint32, c_char = ctypes.c_uint32, ctypes.c_char
        ids = ['uid', 'gid', 'ruid', 'rgid', 'svuid', 'svgid', 'reserved']
        if short:
            fields = [(n, c_uint32) for n in ('pid', 'ppid', 'pgid', 'status')] + [('comm', c_char * 16)] + \
                [(n, c_uint32) for n in ['flags', *ids]]
        else:
            fields = [(n, c_uint32) for n in ('flags', 'status', 'xstatus', 'pid', 'ppid', *ids)] + \
                [('comm', c_char * 16), ('name', c_char * 32)] + \
                [(n, c_uint32) for n in ('files', 'pgid', 'jobc', 'tdev', 'tpgid')] + \
                [('nice', ctypes.c_int32), ('seconds', ctypes.c_uint64), ('microseconds', ctypes.c_uint64)]
        _MAC_FORMS[short] = type('ProcessShortInfo' if short else 'ProcessInfo', (ctypes.Structure,),
                                 {'_fields_': fields})
    return _MAC_FORMS[short]


def _mac_info(pid, short):
    """(the proc_bsdinfo or proc_bsdshortinfo of `pid` or None, errno)."""
    import ctypes
    lib, _host = _libsystem()
    info = _mac_form(short)()
    flavor = _PROC_PIDT_SHORTBSDINFO if short else _PROC_PIDTBSDINFO
    ctypes.set_errno(0)
    if lib.proc_pidinfo(int(pid), flavor, 0, ctypes.byref(info), ctypes.sizeof(info)) != ctypes.sizeof(info):
        return None, ctypes.get_errno()
    return info, 0


def _mac_stat(pid):
    """_stat() on macOS: (name, state, parent pid, session id, start time in microseconds since the epoch). The start
    time is None for a process of someone else's. None: gone, or exited and only waiting to be collected."""
    try:
        pid = int(pid)
    except (ValueError, TypeError):
        return None
    if pid <= 0:
        return None
    full, _error = _mac_info(pid, False)
    info = full if full is not None else _mac_info(pid, True)[0]
    if info is None:
        return None
    name = (full.name if full is not None else b'') or info.comm
    state = 'Z' if info.status == _SZOMB else 'T' if info.status == _SSTOP else 'R'
    try:
        session = os.getsid(pid)
    except OSError:
        session = 0
    stamp = None if full is None else full.seconds * 1_000_000 + full.microseconds
    return name.decode('utf-8', 'replace'), state, int(info.ppid), session, stamp


def _mac_exited(pid):
    """True for a process that has exited and not been collected: the kernel no longer describes it, yet its pid is
    still taken."""
    try:
        pid = int(pid)
    except (ValueError, TypeError):
        return False
    if pid <= 0:
        return False
    info, error = _mac_info(pid, True)
    if info is not None:
        return info.status == _SZOMB
    if error != _ESRCH:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        pass
    return True


def _mac_pids():
    import ctypes
    lib, _host = _libsystem()
    room = lib.proc_listallpids(None, 0)
    if room <= 0:
        return []
    pids = (ctypes.c_int * (room + 512))()
    count = lib.proc_listallpids(pids, ctypes.sizeof(pids))
    return [p for p in pids[:max(0, count)] if p > 0]


def _mac_sysctl(mib):
    """The bytes sysctl answers for the numbers in `mib`, or None."""
    import ctypes
    lib, _host = _libsystem()
    names = (ctypes.c_int * len(mib))(*mib)
    size = ctypes.c_size_t(0)
    if lib.sysctl(names, len(mib), None, ctypes.byref(size), None, 0) or not size.value:
        return None
    data = ctypes.create_string_buffer(size.value + 4096)      # it may have grown since it was asked its size
    size = ctypes.c_size_t(len(data))
    if lib.sysctl(names, len(mib), data, ctypes.byref(size), None, 0):
        return None
    return data.raw[:size.value]


def _mac_sysctl_name(name):
    import ctypes
    lib, _host = _libsystem()
    size = ctypes.c_size_t(0)
    if lib.sysctlbyname(name.encode(), None, ctypes.byref(size), None, 0) or not size.value:
        return None
    data = ctypes.create_string_buffer(size.value)
    if lib.sysctlbyname(name.encode(), data, ctypes.byref(size), None, 0):
        return None
    return data.raw[:size.value]


_CTL_KERN, _KERN_PROCARGS2 = 1, 49


def _mac_arguments(data):
    """The argument list in what KERN_PROCARGS2 answers: the count, the program's path, padding, then the arguments
    (and the environment, which is left out)."""
    if not data or len(data) < 4:
        return []
    count = int.from_bytes(data[:4], sys.byteorder)
    end = data.find(b'\0', 4)
    if end < 0:
        return []
    while end < len(data) and data[end] == 0:
        end += 1
    parts = data[end:].split(b'\0')
    return [a.decode('utf-8', 'replace') for a in parts[:count]]


def _mac_image(pid):
    import ctypes
    lib, _host = _libsystem()
    try:
        data = ctypes.create_string_buffer(4096)
        length = lib.proc_pidpath(int(pid), data, len(data))
    except (ValueError, TypeError, ctypes.ArgumentError):
        return None
    return data.value.decode('utf-8', 'surrogateescape') if length > 0 else None


def _mac_memory():
    """{'total', 'available', 'swap_free'} in bytes; what can't be read is left out. Available is the total less what
    programs hold (their own pages, wired and compressed ones): the file cache counts as free, as it is given back."""
    import ctypes
    out = {}
    total = _mac_sysctl_name('hw.memsize')
    if total:
        out['total'] = int.from_bytes(total, sys.byteorder)
    c32, c64 = ctypes.c_uint32, ctypes.c_uint64

    class Statistics(ctypes.Structure):        # <mach/vm_statistics.h> vm_statistics64
        _fields_ = [(n, c32) for n in ('free', 'active', 'inactive', 'wired')] + \
            [(n, c64) for n in ('zero_fill', 'reactivations', 'pageins', 'pageouts', 'faults', 'cow_faults', 'lookups',
                                'hits', 'purges')] + [(n, c32) for n in ('purgeable', 'speculative')] + \
            [(n, c64) for n in ('decompressions', 'compressions', 'swapins', 'swapouts')] + \
            [(n, c32) for n in ('compressor', 'throttled', 'external', 'internal')] + [('uncompressed', c64)]

    lib, mach_host = _libsystem()
    reading = Statistics()
    count = c32(ctypes.sizeof(reading) // 4)
    if 'total' in out and not lib.host_statistics64(mach_host, 4, ctypes.byref(reading), ctypes.byref(count)):
        held = max(0, reading.internal - reading.purgeable) + reading.wired + reading.compressor
        out['available'] = max(0, out['total'] - held * lib.getpagesize())
    swap = _mac_sysctl_name('vm.swapusage')
    if swap and len(swap) >= 24:                # struct xsw_usage: total, available, used
        out['swap_free'] = int.from_bytes(swap[8:16], sys.byteorder)
    return out


_MNT_LOCAL = 0x00001000


def _mac_on_network(path):
    """Is the volume holding `path` (or its nearest folder that exists) not a local one? False when unknown."""
    import ctypes
    c32, c64 = ctypes.c_uint32, ctypes.c_uint64

    class Volume(ctypes.Structure):             # <sys/mount.h> struct statfs (64-bit inodes)
        _fields_ = [('bsize', c32), ('iosize', ctypes.c_int32)] + \
            [(n, c64) for n in ('blocks', 'bfree', 'bavail', 'files', 'ffree')] + \
            [('fsid', c32 * 2), ('owner', c32), ('type', c32), ('flags', c32), ('subtype', c32),
             ('typename', ctypes.c_char * 16), ('on', ctypes.c_char * 1024), ('origin', ctypes.c_char * 1024),
             ('reserved', c32 * 8)]

    lib, _host = _libsystem()
    call = getattr(lib, 'statfs$INODE64', None) or lib.statfs          # the first name exists on Intel Macs only
    call.argtypes = [ctypes.c_char_p, ctypes.c_void_p]
    text = os.path.abspath(str(path))
    while not os.path.exists(text) and os.path.dirname(text) != text:
        text = os.path.dirname(text)
    volume = Volume()
    if call(os.fsencode(text), ctypes.byref(volume)):
        return False
    return not volume.flags & _MNT_LOCAL


# ------------------------------------------------------------------ memory (off Windows: /proc/meminfo)

def _meminfo():
    try:
        with open('/proc/meminfo', 'rb') as fh:
            return {line.split(b':')[0].decode(): int(line.split()[1]) * 1024 for line in fh if b':' in line}
    except (OSError, ValueError, IndexError):
        return {}


def cpu_name():
    """Off Windows: the processor's name from /proc/cpuinfo (macOS: from the kernel), '' when it says none."""
    if MAC:
        return (_mac_sysctl_name('machdep.cpu.brand_string') or b'').rstrip(b'\0').decode('utf-8', 'replace').strip()
    try:
        with open('/proc/cpuinfo', encoding='utf-8', errors='replace') as fh:
            return next((line.split(':', 1)[1].strip() for line in fh if line.startswith('model name')), '')
    except OSError:
        return ''


_PF = {'avx': 39, 'avx2': 40, 'avx512f': 41}    # Windows' IsProcessorFeaturePresent numbers (winnt.h)
_PF_SSSE3 = 36                                  # added with them: every x86-64 processor of the last 15 years has it


def cpu_features():
    """What the processor can do, for programs built for some of it (#179): {'arch': 'x86_64' | 'arm64' | ...,
    'avx', 'avx2', 'fma', 'avx512f': True | False | None}. None is not known: Windows says nothing of FMA, and a
    Windows too old to know these numbers says False for all of them, so its answers count only when it also says
    SSSE3 or AVX (a Celeron without AVX still says SSSE3); macOS's features are not read, only whether it is Apple
    silicon (the kernel's answer, also under Rosetta)."""
    import platform
    m = (platform.machine() or '').lower()
    arch = {'amd64': 'x86_64', 'x64': 'x86_64', 'aarch64': 'arm64'}.get(m, m)
    out = {'arch': arch, 'avx': None, 'avx2': None, 'fma': None, 'avx512f': None}
    if WINDOWS:
        try:
            import ctypes
            present = ctypes.windll.kernel32.IsProcessorFeaturePresent
            got = {k: bool(present(n)) for k, n in _PF.items()}
            known = got['avx'] or bool(present(_PF_SSSE3))
        except (AttributeError, OSError):
            return out
        if known:
            out.update(got)
        return out
    if MAC:
        try:
            arm = _mac_sysctl_name('hw.optional.arm64')
        except (AttributeError, OSError):
            arm = None
        if arm:
            out['arch'] = 'arm64' if int.from_bytes(arm[:4], 'little') else arch
        return out
    try:
        with open('/proc/cpuinfo', encoding='utf-8', errors='replace') as fh:
            flags = next((line.split(':', 1)[1].split() for line in fh if line.startswith('flags')), None)
    except OSError:
        flags = None
    if flags is not None:
        out.update({k: k in flags for k in ('avx', 'avx2', 'fma', 'avx512f')})
    return out


def memory_free():
    """(physical memory free, memory a program can still get: that plus free swap) in bytes, or (None, None). macOS
    grows its swap as it goes, so the second figure counts only the swap that is free now."""
    if MAC:
        reading = _mac_memory()
        if 'available' not in reading:
            return None, None
        return reading['available'], reading['available'] + reading.get('swap_free', 0)
    info = _meminfo()
    if 'MemAvailable' not in info:
        return None, None
    return info['MemAvailable'], info['MemAvailable'] + info.get('SwapFree', 0)


def memory_total():
    """Physical memory in bytes, or None."""
    if MAC:
        return _mac_memory().get('total')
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


# ------------------------------------------------------------------ processes (off Windows: /proc, or macOS's calls)

def _stat(pid):
    """(name, state, parent pid, session id, start time in clock ticks since boot) from /proc/<pid>/stat, or None.
    macOS: see _mac_stat."""
    if MAC:
        return _mac_stat(pid)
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


def pids():
    """The pids of every process there is, off Windows (exited ones waiting to be collected too on Linux), or None
    when they can't be listed."""
    if MAC:
        return _mac_pids() or None
    try:
        return [int(entry) for entry in os.listdir('/proc') if entry.isdigit()]
    except OSError:
        return None


def process_table():
    """{pid: (parent pid, program name)} of the running processes, off Windows."""
    out = {}
    if MAC:
        for pid in _mac_pids():
            info = _mac_info(pid, True)[0]
            if info is not None and info.status != _SZOMB:
                out[pid] = (int(info.ppid), info.comm.decode('utf-8', 'replace'))
        return out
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
    """True when the process has exited and only waits to be collected (a zombie)."""
    if MAC:
        return _mac_exited(pid)
    row = _stat(pid)
    return bool(row) and row[1] in ('Z', 'X')


def process_stamp(pid):
    """The running process's start time (an int: its identity beside its pid; clock ticks since boot on Linux,
    microseconds since the epoch on macOS), or None."""
    row = _stat(pid)
    return None if row is None or row[1] in ('Z', 'X') else row[4]


def process_started(pid):
    """When the running process started, in seconds since the epoch, or None."""
    ticks = process_stamp(pid)
    if ticks is None:
        return None
    if MAC:
        return ticks / 1_000_000
    try:
        with open('/proc/stat', 'rb') as fh:
            boot = next(int(line.split()[1]) for line in fh if line.startswith(b'btime '))
    except (OSError, StopIteration, ValueError):
        return None
    return boot + ticks / os.sysconf('SC_CLK_TCK')


def process_image(pid):
    """The full path of the running process's program, or None (another user's, or gone)."""
    if MAC:
        return _mac_image(pid)
    try:
        return os.readlink(f'/proc/{int(pid)}/exe')
    except (OSError, ValueError, TypeError):
        return None


def command_line(pid):
    """The process's arguments as a list, or [] (gone, or not readable)."""
    if MAC:
        try:
            return _mac_arguments(_mac_sysctl((_CTL_KERN, _KERN_PROCARGS2, int(pid))))
        except (ValueError, TypeError, OverflowError):
            return []
    try:
        with open(f'/proc/{int(pid)}/cmdline', 'rb') as fh:
            data = fh.read()
    except (OSError, ValueError, TypeError):
        return []
    return [a.decode('utf-8', 'replace') for a in data.split(b'\0')[:-1]]


def process_name(pid):
    """The running (or exited, uncollected) process's short program name, or None."""
    row = _stat(pid)
    return row[0] if row else None


def process_exists(pid):
    """Is the pid taken at all (running, or exited and not yet collected)? Off Windows."""
    if not MAC:
        return os.path.exists(f'/proc/{int(pid)}')
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except OverflowError:
        return False
    except OSError:
        return True
    return int(pid) > 0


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
    """The running processes in process group `group` that started at or after `since` (as process_stamp counts)."""
    found = []
    if MAC:
        for pid in _mac_pids():
            info = _mac_info(pid, False)[0]
            if info is not None and info.status != _SZOMB and info.pgid == group and \
                    info.seconds * 1_000_000 + info.microseconds >= since:
                found.append(pid)
        return found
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


@contextlib.contextmanager
def watch_file(path):
    """Arm before reading. Windows notifies on the containing directory; elsewhere watch the file stamp."""
    if WINDOWS:
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32')
        kernel.FindFirstChangeNotificationW.argtypes = (wintypes.LPCWSTR, wintypes.BOOL, wintypes.DWORD)
        kernel.FindFirstChangeNotificationW.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.FindNextChangeNotification.argtypes = (wintypes.HANDLE,)
        kernel.FindCloseChangeNotification.argtypes = (wintypes.HANDLE,)
        file_name, last_write, wait_timeout = 1, 16, 258
        handle = kernel.FindFirstChangeNotificationW(str(path.parent), False, file_name | last_write)
        if handle and handle != wintypes.HANDLE(-1).value:
            def notified(seconds):
                result = kernel.WaitForSingleObject(handle, max(1, int(seconds * 1000)))
                if result == 0 and kernel.FindNextChangeNotification(handle):
                    return
                if result != wait_timeout:
                    time.sleep(min(seconds, 0.1))

            try:
                yield notified
            finally:
                kernel.FindCloseChangeNotification(handle)
            return

    def stamp():
        try:
            info = path.stat()
            return info.st_ino, info.st_mtime_ns, info.st_size
        except OSError:
            return None

    previous = stamp()

    def changed(seconds):
        nonlocal previous
        until = time.monotonic() + seconds
        while (current := stamp()) == previous:
            remaining = until - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(remaining, 0.1))
        previous = current

    yield changed


# ------------------------------------------------------------------ the editor's local socket

def local_socket(name):
    """Where a Qt local server named `name` listens off Windows: the name itself when it is a path, else in Qt's temp
    folder (TMPDIR; without it the person's own temp folder on macOS; else /tmp)."""
    if name.startswith('/'):
        return name
    folder = os.environ.get('TMPDIR')
    if not folder and MAC:
        try:
            folder = os.confstr(65537)              # _CS_DARWIN_USER_TEMP_DIR
        except (OSError, ValueError):
            folder = None
    return os.path.join(folder or '/tmp', name)


def socket_too_long(path):
    """The plain words when `path` is longer than a local socket's address holds on macOS (103 bytes; Linux's 107 is
    reported by the system itself, as before), else None."""
    if not MAC or WINDOWS or len(os.fsencode(str(path))) < 104:
        return None
    return (f'The path of the window\'s socket is longer than macOS allows ({len(os.fsencode(str(path)))} bytes, the '
            f'most is 103): {path}. A shorter temporary folder (TMPDIR) or window name fixes it.')


if __name__ == '__main__' and sys.argv[1:] == ['--watch']:
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    _watch(sys.stdin.buffer)
