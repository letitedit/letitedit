"""Activate a checked release under install.sh's prefix lock. Linux/glibc, and macOS (release/macos/package/setup.sh):
the two system calls that differ are in flush() and exchange()."""
import ctypes
import errno
import importlib.util
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys


INVENTORY = '.package-files'
DATA_ROOTS = frozenset(('appdata', 'cache', 'envs', 'instances', 'jobs', 'maps', 'on-demand',
                        'studio', 'new-video-runs', 'My Looks', 'Projects', 'temp'))
DATA_FILES = frozenset(('chat/panel.json', 'fonts/installed.json', 'setup/registrations.json', 'setup/register.json'))
DEFAULTS = ('settings.json', 'vfx/settings.json')
MODEL_FILES = frozenset(('models/manifest.json', 'models/beat-finder/beat_this_final0_fp16.onnx'))
CONTROL_FILES = frozenset((INVENTORY, '.prefix', '.previous', 'env', 'python', 'setup/install.log'))
RETRY_FILES = frozenset(Path(p) for p in (
    INVENTORY, '.prefix', 'env', 'python', 'uninstall.sh', 'letitedit',
    'setup/activate_version.py', 'setup/letitedit-install.json', 'setup/letitedit_setup.py',
))
if sys.platform == 'darwin':        # the Mac's double-click uninstaller stays usable until the end, like uninstall.sh
    RETRY_FILES |= {Path('Uninstall letitedit.command')}


def package_path(path):
    """Settings defaults are seeds. Writable roots and private state cannot be package entries."""
    name = path.as_posix()
    top = path.parts[0]
    return (top not in DATA_ROOTS and name not in DATA_FILES
            and (top != 'models' or name in MODEL_FILES)
            and not any(name.startswith(seed + '/') for seed in DEFAULTS))


def files_under(path, base):
    """List the files and links, without walking a symlink or swallowing a read error."""
    if path.is_symlink() or not path.is_dir():
        if os.path.lexists(path):
            yield path.relative_to(base)
        return
    for folder, dirs, names in os.walk(path, onerror=raise_error):
        links = [name for name in dirs if (Path(folder) / name).is_symlink()]
        dirs[:] = [name for name in dirs if name not in links]
        folder = Path(folder)
        yield from ((folder / name).relative_to(base) for name in names + links)


def raise_error(error):
    raise error


def read_inventory(folder):
    return {Path(os.fsdecode(name)) for name in (folder / INVENTORY).read_bytes().split(b'\0') if name}


def write_inventory(folder, paths):
    (folder / INVENTORY).write_bytes(b''.join(os.fsencode(p) + b'\0' for p in sorted(paths)))


def same_file(left, right):
    if left.is_symlink():
        return right.is_symlink() and left.readlink() == right.readlink()
    return not right.is_symlink() and right.exists() and left.samefile(right)


def carry_file(source, target):
    # Both paths are on the prefix filesystem. A hard link keeps the file without copying its contents, and a failed
    # activation can throw the candidate away without changing the original. Preserve symlinks themselves.
    if any(p.is_symlink() for p in target.parents):
        raise RuntimeError(f'Cannot keep {source}: {target.parent} contains a symbolic link.')
    if os.path.lexists(target):
        if not same_file(source, target):
            raise RuntimeError(f'Cannot update: the package and your file {source} use the same path.')
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_symlink():
        target.symlink_to(source.readlink())
    else:
        os.link(source, target, follow_symlinks=False)


def carry_work(root, store, old, stage, entries, inventory, had_install):
    if old == store / 'legacy':
        if not had_install:
            return
        # Only flat paths about to be put behind the version switch need carrying. A previous interrupted migration
        # may already have moved some of them. Without an inventory, carry paths outside the new package's file list.
        sources = []
        for rel in entries:
            if rel.as_posix() in CONTROL_FILES:
                continue
            public = root / rel
            target = Path(os.path.relpath(store / 'current' / rel, public.parent))
            base = old if public.is_symlink() and public.readlink() == target else root
            sources.extend((base, p) for p in files_under(base / rel, base))
        known = inventory | {Path(p) for p in CONTROL_FILES}
    else:
        known = (read_inventory(old) if (old / INVENTORY).is_file() else inventory) | {Path(p) for p in CONTROL_FILES}
        sources = [(old, p) for p in files_under(old, old) if not package_owned(p, known)]
        # Mixed directories like vfx also contain real prefix paths outside the version switch.
        for rel in entries:
            public = root / rel
            target = Path(os.path.relpath(store / 'current' / rel, public.parent))
            if not (public.is_symlink() and public.readlink() == target):
                sources.extend((root, p) for p in files_under(public, root))
        known = set()
    for base, rel in sources:
        if rel not in known:
            carry_file(base / rel, stage / rel)


def can_prune(folder, active):
    if not (folder / INVENTORY).is_file():
        # An old installer did not record ownership. Leave its files recoverable in the original version folder.
        return not any(folder.iterdir())
    known = read_inventory(folder) | {Path(p) for p in CONTROL_FILES}
    return all(package_owned(rel, known) or same_file(folder / rel, active / rel)
               for rel in files_under(folder, folder))


def package_owned(rel, owned):
    if rel in owned:
        return True
    if rel.suffix == '.pyc' and rel.parent.name == '__pycache__':
        try:
            return Path(importlib.util.source_from_cache(str(rel))) in owned
        except ValueError:
            pass
    return False


def remove_empty(folder):
    try:
        folder.rmdir()
    except OSError as exc:
        if exc.errno not in (errno.ENOENT, errno.ENOTEMPTY):
            raise


def prune_files(folder, owned, remove_duplicate=None):
    """Unlink only recorded files or copies already kept in the active version. Leave late writes in place."""
    deletions = [folder / rel for rel in files_under(folder, folder)
                 if package_owned(rel, owned)
                 or (remove_duplicate is not None and same_file(folder / rel, remove_duplicate / rel))]
    for file in deletions:
        file.unlink(missing_ok=True)
    for directory in empty_after_removal(folder, deletions):
        remove_empty(directory)


def empty_after_removal(folder, deletions):
    """List package directories that become empty in leaf-first order."""
    removed = set(deletions)
    candidates = {folder}
    for path in deletions:
        candidates.update(parent for parent in path.parents if parent.is_relative_to(folder))
    directories = []
    for directory in sorted(candidates, key=lambda p: (-len(p.parts), p)):
        if directory.is_dir() and all(child in removed for child in directory.iterdir()):
            directories.append(directory)
            removed.add(directory)
    return directories


def release_removal(folder, active):
    owned = read_inventory(folder) | {Path(p) for p in CONTROL_FILES}
    files = list(files_under(folder, folder))
    deletions = [folder / rel for rel in files if package_owned(rel, owned) and rel != Path(INVENTORY)]
    if all(package_owned(rel, owned) for rel in files):
        deletions.append(folder / INVENTORY)
    planned = deletions + empty_after_removal(folder, deletions)
    retry = [path for path in planned if folder == active and path.relative_to(folder) in RETRY_FILES]
    # Keep directories that contain controls until the controls can be removed.
    finish = set(retry) | {parent for path in retry for parent in path.parents}
    return [path for path in planned if path not in finish], [path for path in planned if path in finish]


def check_deletions(paths):
    for path in paths:
        parent = path.parent
        info = parent.stat()
        owner = path.lstat().st_uid if os.path.lexists(path) else os.geteuid()
        sticky = info.st_mode & stat.S_ISVTX and os.geteuid() not in (0, info.st_uid, owner)
        if sticky or not os.access(parent, os.W_OK | os.X_OK, effective_ids=True):
            raise PermissionError(f'Cannot remove {path}. Check write permissions on {parent} and try again.')
        if path.is_dir() and not path.is_symlink() and os.path.ismount(path):
            raise PermissionError(f'Cannot remove the mounted directory {path}. Unmount it and try again.')


def remove_paths(paths):
    for path in paths:
        if not path.is_symlink() and path.is_dir():
            remove_empty(path)
        else:
            path.unlink(missing_ok=True)


def uninstall_program(root, check_only=False):
    """Preflight the complete ordinary removal and retain the retry tools through the file cleanup."""
    store = root / '.letitedit-versions'
    current = store / 'current'
    active = current.resolve(strict=True)
    if active.parent != store:
        raise RuntimeError(f'Unexpected active version in {store}.')
    if not (active / INVENTORY).is_file():
        raise RuntimeError(f'Cannot distinguish installed files from working files in {active}.')
    deletions, finish, runtimes = [], [], []
    for folder in sorted(store.iterdir()):
        if folder.is_symlink() or not folder.is_dir():
            continue
        if folder.name.startswith('runtime.'):
            if (folder / INVENTORY).is_file():
                # Runtime ownership is separate from the program. Leave runtimes with additions intact.
                owned = read_inventory(folder) | {Path(INVENTORY)}
                paths = list(files_under(folder, folder))
                if all(package_owned(rel, owned) for rel in paths):
                    files = [folder / rel for rel in paths]
                    runtimes.extend(files + empty_after_removal(folder, files))
        elif folder.name.startswith('release.') and (folder / INVENTORY).is_file():
            files, controls = release_removal(folder, active)
            deletions.extend(files)
            finish.extend(controls)
        # Old versions without an inventory can contain user files anywhere. Leave them recoverable.
    removed = set(deletions + finish)
    mixed = ('setup', 'chat', 'vfx', 'models')
    for item in sorted(root.iterdir()):
        if item.name == store.name or (item.is_dir() and not item.is_symlink() and item.name not in mixed):
            continue
        public_files = []
        for rel in list(files_under(item, root)):
            public = root / rel
            target = Path(os.path.relpath(current / rel, public.parent))
            if public.is_symlink() and public.readlink() == target and (
                active / rel in removed or not public.exists()
            ):
                public_files.append(public)
        if item.name in mixed and item.is_dir() and not item.is_symlink():
            public_files.extend(empty_after_removal(item, public_files))
        finish.extend(public_files)
    if active in removed:
        finish.append(current)
    check_deletions(deletions + finish + runtimes + [root / '.letitedit-uninstalled'])
    if check_only:
        return
    remove_paths(deletions)
    (root / '.letitedit-uninstalled').touch()
    remove_paths(finish)
    # The active interpreter is available until the program removal has finished. A disk error at
    # this point leaves a retired runtime, with any remaining files still in the version store.
    try:
        remove_paths(runtimes)
    except OSError as exc:
        print(f'The program was removed. Some retired Python files were kept: {exc}', file=sys.stderr)


def exchange(left, right):
    """Move a flat install behind its stable names without a gap, even if killed here."""
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == 'darwin':
        failed = libc.renamex_np(os.fsencode(left), os.fsencode(right), 0x2)        # RENAME_SWAP
    else:
        failed = libc.renameat2(-100, os.fsencode(left), -100, os.fsencode(right), 2)
    if failed != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(left))


def flush(folder):
    """Write out what is still delayed on the folder's disk, so a full or failing disk shows before the switch."""
    if sys.platform != 'darwin':
        subprocess.run(['sync', '-f', str(folder)], check=True)
        return
    import fcntl
    os.sync()                       # macOS has no `sync -f`: queue every delayed write...
    fd = os.open(folder, os.O_RDONLY)
    try:
        fcntl.fcntl(fd, fcntl.F_FULLFSYNC)                       # ...and have the drive empty its cache
    finally:
        os.close(fd)


def expose(root, store, old, relative):
    """Keep the old object reachable at root/relative until current changes."""
    public = root / relative
    public.parent.mkdir(parents=True, exist_ok=True)
    target = Path(os.path.relpath(store / 'current' / relative, public.parent))
    if public.is_symlink() and public.readlink() == target:
        return
    if not os.path.lexists(public):
        public.symlink_to(target)
        return
    saved = old / relative
    saved.parent.mkdir(parents=True, exist_ok=True)
    # A killed migration can leave this unexchanged link. Retrying finishes it.
    if not os.path.lexists(saved):
        saved.symlink_to(target)
    if not saved.is_symlink() or saved.readlink() != target:
        raise RuntimeError(f'Cannot migrate {public}: the saved name is already occupied.')
    exchange(public, saved)


def program_entries(stage):
    """Only package files in folders that also hold settings, downloads or logs."""
    for item in sorted(stage.iterdir()):
        if item.name.startswith('.') or item.name in DATA_ROOTS or item.name == 'settings.json':
            continue
        if item.name == 'models':
            yield from (p.relative_to(stage) for p in item.rglob('*') if p.is_file())
        elif item.name in ('setup', 'vfx', 'chat'):
            for p in sorted(item.iterdir()):
                if p.relative_to(stage).as_posix() not in DATA_FILES | set(DEFAULTS):
                    yield p.relative_to(stage)
        else:
            yield Path(item.name)


def mirror_flat_install(root, store, legacy, entries):
    """Old code resolves its own path. Give it a complete view even halfway through migration.

    The same relative link can be read from two places. Under legacy it reaches the original
    prefix through the mirror below. Once exchanged into the prefix it reaches current/ instead.
    Existing paths always resolve, including between the kernel calls or after an interruption.
    """
    mirror = legacy / store.name / 'current'
    mirror.parent.mkdir(exist_ok=True)
    if not mirror.is_symlink():
        mirror.symlink_to(root)
    parents = {parent for rel in entries for parent in rel.parents}

    def visit(relative):
        public, saved = root / relative, legacy / relative
        if relative in entries:
            target = Path(os.path.relpath(store / 'current' / relative, public.parent))
            if not os.path.lexists(saved) and not (public.is_symlink() and public.readlink() == target):
                saved.symlink_to(target)
        elif relative in parents:
            saved.mkdir(exist_ok=True)
            for child in public.iterdir():
                if child != store:
                    visit(relative / child.name)
        elif not os.path.lexists(saved):
            saved.symlink_to(public)

    visit(Path('.'))
    # These writable folders can first be created while an interrupted flat install is still active.
    for name in DATA_ROOTS | {'models'}:
        if not os.path.lexists(legacy / name):
            (legacy / name).symlink_to(root / name)


def install_default(src, dst):
    if src.is_file() and not os.path.lexists(dst):
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name('.' + dst.name + '.install')
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)


def activate(root, stage, new_runtime=None):
    store = stage.parent
    current = store / 'current'
    legacy = store / 'legacy'
    if not current.is_symlink():
        legacy.mkdir(exist_ok=True)
        current.symlink_to(legacy.name)
    old = current.resolve(strict=True)
    if old.parent != store or (old != legacy and not old.name.startswith('release.')):
        raise RuntimeError(f'Unexpected active version in {store}.')
    had_install = (root / 'setup/letitedit-install.json').is_file()
    if not (stage / 'setup/install-env.log').exists() and (root / 'setup/install-env.log').is_file():
        shutil.copyfile(root / 'setup/install-env.log', stage / 'setup/install-env.log')
    (stage / 'setup/install.log').symlink_to(store / 'install.log')
    inventory = {p for p in files_under(stage, stage) if p.as_posix() not in CONTROL_FILES}
    reserved = {p.name for p in stage.iterdir()} & DATA_ROOTS
    reserved |= {p.as_posix() for p in inventory if not package_path(p)}
    if reserved:
        raise RuntimeError('Package contains writable paths: ' + ', '.join(sorted(reserved)))
    entries = list(program_entries(stage))
    carry_work(root, store, old, stage, entries, inventory, had_install)
    write_inventory(stage, inventory)
    if new_runtime is not None:
        write_inventory(new_runtime, files_under(new_runtime, new_runtime))
    if old == legacy and had_install:
        mirror_flat_install(root, store, legacy, set(entries))
        flush(store)  # old paths survive an interrupted migration
    for rel in entries:
        expose(root, store, old, rel)

    # An unchanged flat-install venv has absolute paths under the prefix. Keep
    # both its managed Python and the venv reachable together across later updates.
    for name in ('env', 'python'):
        link = stage / name
        if link.readlink() == root / name:
            link.unlink()
            link.symlink_to(legacy / name)
    for name in DEFAULTS:
        install_default(stage / name, root / name)
    for name in ('models', 'appdata'):
        (root / name).mkdir(exist_ok=True)

    if had_install:
        (stage / '.previous').symlink_to(old)
    pending = store / 'switch'
    pending.unlink(missing_ok=True)
    pending.symlink_to(stage.name)
    # Flush delayed writes (including ENOSPC from writeback) before exposing the candidate.
    flush(store)
    fd = os.open(store, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.replace(pending, current)  # sole commit point
        try:
            os.fsync(fd)  # persist the selection before pruning the older fallback
        except OSError as exc:
            print(f'The update is active. Keeping all previous versions after a disk error: {exc}', file=sys.stderr)
            return
    finally:
        os.close(fd)

    # Keep the last working program and every runtime it or the new program uses.
    keep = {stage}
    if had_install:
        keep.add(old)
    runtimes = {(release / 'env').resolve().parent for release in keep}
    for folder in store.iterdir():
        if folder in keep or folder.is_symlink() or not folder.is_dir():
            continue
        if folder not in runtimes and folder.name.startswith('runtime.'):
            if (folder / INVENTORY).is_file():
                try:
                    owned = read_inventory(folder) | {Path(INVENTORY)}
                    if all(package_owned(rel, owned) for rel in files_under(folder, folder)):
                        prune_files(folder, owned)
                        continue
                except OSError as exc:
                    print(f'Could not clean up {folder}: {exc}', file=sys.stderr)
            print(f'Keeping {folder} because it may contain working files.', file=sys.stderr)
        elif folder not in runtimes and (folder == legacy or folder.name.startswith('release.')):
            try:
                if can_prune(folder, stage):
                    if (folder / INVENTORY).is_file():
                        prune_files(folder, read_inventory(folder) | {Path(p) for p in CONTROL_FILES}, stage)
                    else:
                        remove_empty(folder)
                else:
                    print(f'Keeping {folder} because it may contain working files.', file=sys.stderr)
            except OSError as exc:
                print(f'Could not check {folder} for working files. It was kept: {exc}', file=sys.stderr)


if __name__ == '__main__':
    if sys.argv[1] in ('--check-remove-program', '--remove-program'):
        try:
            uninstall_program(Path(sys.argv[2]), check_only=sys.argv[1] == '--check-remove-program')
        except (OSError, RuntimeError) as exc:
            sys.exit(str(exc))
    else:
        activate(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]) if len(sys.argv) > 3 else None)
