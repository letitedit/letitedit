"""Programs this code starts never open a console window, and so never take the keyboard focus (T52).

On Windows a console program started by a program that has no console of its own (the editor, a service, pythonw, a hidden
helper) opens a window of its own, and on a PC whose default terminal is Windows Terminal that window is a real, focused
terminal for a moment: whoever is typing in another window loses what they were typing. CREATE_NO_WINDOW prevents it.

`import quiet_subprocess` (done by the tool server, the Python module, the render lock and the job code) makes every
subprocess.Popen (and so run, call, check_output and asyncio's subprocesses) start with CREATE_NO_WINDOW, unless the caller
chose its own console behaviour (CREATE_NEW_CONSOLE, DETACHED_PROCESS, CREATE_NO_WINDOW already set). Nothing else changes: pipes,
exit codes and output are the same. A program that really wants a console asks for CREATE_NEW_CONSOLE.

Off Windows no program opens a console window, and Python refuses any creationflags there: the same import drops them
(so callers say what they want once, in Windows' words). The one thing kept is below-normal priority
(BELOW_NORMAL_PRIORITY_CLASS), which becomes a nice of 10 on the child.

Off Windows the import also takes the app's own library folder out of LD_LIBRARY_PATH, and its Qt folders out of the
environment (the app's launcher sets them, and what the app starts inherits them): the system's programs (a browser, git,
the desktop's file manager) can't run with the older libraries of the app. The engine's programs are started through
wrappers that set the folder for themselves.
"""
import os
import subprocess
import sys
from pathlib import Path

CREATE_NEW_CONSOLE = 0x00000010
DETACHED_PROCESS = 0x00000008
CREATE_NO_WINDOW = 0x08000000
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
NICE = 10
_PATCHED = '_letitedit_quiet'


def install():
    if getattr(subprocess.Popen, _PATCHED, False):
        return
    if sys.platform != 'win32':
        drop_app_libraries(os.environ)
        if sys.platform == 'darwin':
            add_mac_paths(os.environ)
        _install_elsewhere()
        return
    if os.environ.get('LETITEDIT_VISIBLE_CONSOLES'):
        return
    original = subprocess.Popen.__init__

    def init(self, *args, **kwargs):
        flags = kwargs.get('creationflags', 0) or 0
        if not flags & (CREATE_NEW_CONSOLE | DETACHED_PROCESS | CREATE_NO_WINDOW):
            kwargs['creationflags'] = flags | CREATE_NO_WINDOW
        original(self, *args, **kwargs)

    subprocess.Popen.__init__ = init
    setattr(subprocess.Popen, _PATCHED, True)


def drop_app_libraries(env):
    """Takes the letitedit app's folders out of env's library and Qt paths (an app folder holds bin/letitedit)."""
    def ours(folder):
        return any((parent / 'bin' / 'letitedit').exists() for parent in (Path(folder), *Path(folder).parents[:3]))

    for name in ('LD_LIBRARY_PATH', 'QT_PLUGIN_PATH', 'QML2_IMPORT_PATH'):
        value = env.get(name)
        if not value:
            continue
        kept = [folder for folder in value.split(os.pathsep) if folder and not ours(folder)]
        if kept:
            env[name] = os.pathsep.join(kept)
        else:
            del env[name]


MAC_PROGRAM_FOLDERS = ('/opt/homebrew/bin', '/usr/local/bin', '~/.local/bin')


def add_mac_paths(env):
    """macOS gives a program opened from Finder or the Dock a PATH of the system's folders only: the places people's own
    programs are (Homebrew, the AIs' installers, Node) are added at its end, so they are found and so are the programs
    they start (an npm-installed AI needs `node`)."""
    have = [folder for folder in env.get('PATH', os.defpath).split(os.pathsep) if folder]
    for folder in MAC_PROGRAM_FOLDERS:
        folder = os.path.expanduser(folder)
        if folder not in have and os.path.isdir(folder):
            have.append(folder)
    env['PATH'] = os.pathsep.join(have)


def _install_elsewhere():
    original = subprocess.Popen.__init__

    def init(self, *args, **kwargs):
        flags = kwargs.pop('creationflags', 0) or 0
        original(self, *args, **kwargs)
        if flags & BELOW_NORMAL_PRIORITY_CLASS:
            try:
                if os.getpriority(os.PRIO_PROCESS, self.pid) < NICE:
                    os.setpriority(os.PRIO_PROCESS, self.pid, NICE)
            except OSError:
                pass                       # already ended

    subprocess.Popen.__init__ = init
    setattr(subprocess.Popen, _PATCHED, True)


install()
