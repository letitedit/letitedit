"""Manifest of every program file the Windows installer ships and where its source comes from.

    python make_binary_manifest.py --installer <release/installer folder of the build checkout> [--out out.tsv]
                                   [--require-patch 0007]
    python make_binary_manifest.py [app_dir] [out.tsv] [--require-patch 0007]      (a folder, the app\\ folder by default)

--installer lists exactly what letitedit.iss names (its Excludes, the patched modules, the one editor build: the
promoted one, or LETITEDIT_INSTALLER_EXE), so it runs on the checkout the installer is built from, after staging. A file
of app\\ goes by its path there, any other by its path in the install folder (motion/node/node.exe). For each program
file (.exe .dll .node .wasm .pyd .ocx .sys, or a program by its first bytes): SHA-256, size, and the origin:
  msys2 <package> <version>   byte-identical to the file that MSYS2 package installed in C:\\msys64 (source:
                              https://github.com/msys2/MINGW-packages + https://repo.msys2.org/mingw/sources/)
  letitedit-fork             built here from C:\\LetItEdit\\src (letitedit-YYYYMMDD.N.exe)
  mlt-patched                 libmlt-7.dll with the exact patch set recorded for its hash in framework-patches.json
                              (the three patched modules are known files)
  a known file                the origin known-binaries.tsv records for its SHA-256: a package of Shotcut's own MSYS2,
                              one of the MLT modules patched here, or shotcut-26.9.27-ci src/<folder> ..., built by Shotcut's CI from that folder of
                              shotcut-src-26.9.27.txz (and shotcut-patches/<file> where the archive's revision differs;
                              msys2:<package>=<version> for an MSYS2 library compiled into it)
  permissive-no-source (..)  a recorded decision: a file under licences that ask for notices, not source
  redistributable-no-source (..)  a recorded decision: another maker's program shipped as that maker signs it
  unknown                     everything else
check_release_manifest stops a Windows source bundle that lists a file whose origin does not lead to its source;
check_installer stops one whose list is not exactly what the installer ships, or gives a file another origin than this
script finds for it.
Read-only: nothing in app_dir is changed.
"""
import argparse
from collections import Counter
import csv
import functools
import hashlib
import importlib.util
import io
import json
import re
import subprocess
import sys
from pathlib import Path

FRAMEWORK = 'libmlt-7.dll'
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # python -I leaves the script directory off sys.path
import msys2_sources  # noqa: E402

PATCH_MAP = Path(__file__).with_name('framework-patches.json')
KNOWN = Path(__file__).with_name('known-binaries.tsv')
MSYS2_SOURCES = Path(__file__).with_name('msys2-sources.tsv')
# the folders of shotcut-src-26.9.27.txz (SHA-256 c20cef9e...)
SHOTCUT_SRC = frozenset(('FFmpeg', 'OpenBLAS', 'SVT-AV1', 'aom', 'bigsh0t', 'dav1d', 'frei0r', 'gopro2gpx', 'ladspa',
                         'libspatialaudio', 'libvpx', 'libwebp', 'mlt', 'movit', 'nv-codec-headers', 'opencv',
                         'opencv_contrib', 'opus', 'rnnoise', 'rubberband', 'shotcut', 'vid.stab', 'vmaf',
                         'whisper.cpp', 'x264', 'x265_git', 'zimg'))
MSYS = Path(r'C:\msys64')
PACMAN = MSYS / 'usr' / 'bin' / 'pacman.exe'
EDITOR = re.compile(r'letitedit-[0-9]{8}\.[0-9]+\.exe')     # the one name that is an origin: each build has new bytes
BINARY = {'.exe', '.dll', '.node', '.wasm', '.pyd', '.ocx', '.sys'}


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def framework_origin(digest, required=()):
    mapping = json.loads(PATCH_MAP.read_text(encoding='utf-8-sig'))
    if digest not in mapping:
        raise ValueError(f'{FRAMEWORK} SHA-256 {digest} has no patch record in {PATCH_MAP.name}.')
    patches = mapping[digest]
    if not isinstance(patches, list) or not all(isinstance(p, str) and re.fullmatch(r'[0-9]{4}', p) for p in patches):
        raise ValueError(f'Invalid patch list for {digest} in {PATCH_MAP.name}.')
    missing = sorted(set(required).difference(patches))
    if missing:
        raise ValueError(f"{FRAMEWORK} SHA-256 {digest} is missing required patch {', '.join(missing)} "
                         f"(recorded patches: {', '.join(patches) or 'none'}).")
    if not patches:
        return 'shotcut-26.9.27-ci'
    return f"mlt-patched (MLT 63218a28 + mlt-patches {', '.join(patches)})"


def table(path):
    return list(csv.DictReader(io.StringIO(path.read_text(encoding='utf-8-sig')), delimiter='\t'))


def has_source(origin, msys2):
    kind, _, rest = (origin or '').partition(' ')
    if kind in ('letitedit-fork', 'mlt-patched'):
        return True
    if kind in ('permissive-no-source', 'redistributable-no-source'):   # a recorded decision, never a default
        return bool(rest)
    if kind == 'msys2':
        return tuple(rest.split(' ')) in msys2
    if kind == 'shotcut-26.9.27-ci' and rest.startswith('src/'):
        return all(part[4:] in SHOTCUT_SRC if part.startswith('src/') else
                   tuple(part[6:].split('=')) in msys2 if part.startswith('msys2:') else
                   part.startswith('shotcut-patches/') and (HERE / part).is_file() for part in rest.split(' '))
    return False


def check_sources(rows):
    msys2 = {(r['package'], r['version']) for r in table(MSYS2_SOURCES)
             if re.fullmatch(r'[0-9a-f]{64}', r.get('sha256') or '')
             and r['source_url'].endswith('/' + msys2_sources.archive_name(r['package'], r['version']))}
    bad = [f"{r['file']} ({r['origin'] or 'no origin'})" for r in rows if not has_source(r['origin'], msys2)]
    if bad:
        raise ValueError(f'{len(bad)} files have no source in the bundle:\n  ' + '\n  '.join(bad))


def check_release_manifest(manifest, dll, required):
    """Check the source bundle's row against the DLL letitedit.iss actually includes, and every row's source."""
    if not dll.is_file():
        raise ValueError(f'The Windows installer framework is missing: {dll}')
    digest = sha(dll)
    origin = framework_origin(digest, required)
    content = manifest.read_bytes()
    every = table(manifest)
    rows = [r for r in every if (r.get('file') or '').lower() == FRAMEWORK]
    if len(rows) != 1 or (rows[0].get('sha256'), rows[0].get('bytes'), rows[0].get('origin')) != (
            digest, str(dll.stat().st_size), origin):
        raise ValueError(f'{manifest.name} does not describe the installer {FRAMEWORK} ({digest}). '
                         'Regenerate it from the matching app folder with make_binary_manifest.py.')
    check_sources(every)
    return content


def installer_files(installer):
    """{name in the manifest: file} of every program file the installer ships, as its file_list.py reads letitedit.iss."""
    spec = importlib.util.spec_from_file_location('installer_file_list', Path(installer, 'file_list.py'))
    file_list = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(file_list)
    files, missing, unstaged = file_list.shipped()
    # a missing text file is the installer build's own check
    gone = [p for p in missing + unstaged if '*' in Path(p).name or Path(p).suffix.lower() in BINARY]
    if gone:
        raise ValueError(f'The installer in {installer} lists files that are not there: ' + '; '.join(gone))
    programs = [(name.removeprefix('app/'), Path(file)) for file, name in files if is_program(Path(file), Path(name))]
    names = Counter(name.lower() for name, _ in programs)
    twice = [f'{name} ({file})' for name, file in programs if names[name.lower()] > 1]
    if twice:
        raise ValueError('Two program files go by one name in the manifest: ' + '; '.join(twice))
    return dict(programs)


def is_program(path, name):
    """By its ending, or by its first bytes (Windows, ELF, WebAssembly, a static library)."""
    if name.suffix.lower() in BINARY:
        return True
    with path.open('rb') as f:
        head = f.read(8)
    return head[:2] == b'MZ' or head[:4] in (b'\x7fELF', b'\0asm') or head == b'!<arch>\n'


def known_origins():
    return {r['sha256']: r['origin'] for r in table(KNOWN)}


def origin_of(name, path, digest, known):
    """The origin of a program file that is not the framework: what is recorded for its bytes, or the MSYS2 package this
    PC has it from. No name gives a file an origin, but the editor's."""
    if digest in known:
        return known[digest]
    if EDITOR.fullmatch(name):
        return 'letitedit-fork'
    twin = msys_twin(path, Path(name), digest) if MSYS.exists() else None
    return f'msys2 {owner(twin)}' if twin else 'unknown'


def check_installer(rows, files):
    """The manifest's rows against the installer's program files: the same names, the same bytes, the origins found here."""
    listed = {r['file']: r['sha256'] for r in rows}
    bad = [f'{n} (shipped, not listed)' for n in sorted(set(files) - set(listed))]
    bad += [f'{n} (listed, not shipped)' for n in sorted(set(listed) - set(files))]
    bad += [f'{n} (another build than the one listed)' for n in sorted(set(files) & set(listed))
            if sha(files[n]) != listed[n]]
    if bad:
        raise ValueError(f'{len(bad)} program files differ between the manifest and the installer. Regenerate the manifest '
                         'with make_binary_manifest.py --installer on the checkout the installer is built from.\n  '
                         + '\n  '.join(bad))
    known = known_origins()
    for r in rows:
        if r['file'].lower() != FRAMEWORK:          # check_release_manifest reads the framework's own patch record
            found = origin_of(r['file'], files[r['file']], r['sha256'], known)
            if found != r['origin']:
                bad.append(f"{r['file']} (listed as {r['origin']}, found to be {found})")
    if bad:
        raise ValueError(f'{len(bad)} program files have another origin than the manifest says. Regenerate it, or record '
                         f'the origin of a file in {KNOWN.name} by its SHA-256.\n  ' + '\n  '.join(bad))


def msys_twin(p, rel, digest):
    names = [MSYS / 'mingw64' / 'bin' / p.name]
    parts = rel.parts
    if len(parts) > 2 and parts[0] == 'lib' and parts[1] == 'qt6':
        names.append(MSYS / 'mingw64' / 'share' / 'qt6' / 'plugins' / Path(*parts[2:]))
    if len(parts) > 2 and parts[0] == 'lib' and parts[1] == 'qml':
        names.append(MSYS / 'mingw64' / 'share' / 'qt6' / 'qml' / Path(*parts[2:]))
    for n in names:
        if n.exists() and n.stat().st_size == p.stat().st_size and sha(n) == digest:
            return n
    return None


@functools.cache
def pacman(option):
    r = subprocess.run([str(PACMAN), option], capture_output=True, text=True, encoding='utf-8', errors='replace',
                       timeout=120, check=True)
    return [line.partition(' ')[::2] for line in r.stdout.splitlines()]


@functools.cache
def owners():
    return {path: package for package, path in pacman('-Ql')}


def owner(path):
    try:
        name = owners().get('/' + Path(path).relative_to(MSYS).as_posix())
        return f"{name} {dict(pacman('-Q'))[name]}" if name else '?'
    except (OSError, KeyError, subprocess.SubprocessError):
        return '?'


def main(argv=None):
    parser = argparse.ArgumentParser(description='List Windows binaries and their verified origins.')
    parser.add_argument('app_dir', type=Path, nargs='?', default=Path(r'C:\LetItEdit\app'))
    parser.add_argument('out', type=Path, nargs='?', default=Path(__file__).with_name('app-binaries-manifest.tsv'))
    parser.add_argument('--installer', type=Path, help='list what this release/installer folder ships')
    parser.add_argument('--out', dest='out_file', type=Path)
    parser.add_argument('--require-patch', action='append', default=[], help='required framework patch, repeatable')
    args = parser.parse_args(argv)
    rows = []
    known = known_origins()
    out = args.out_file or args.out
    if args.installer:
        try:
            files = installer_files(args.installer)
        except ValueError as exc:
            parser.exit(1, f'{exc}\n')
        frameworks = [p for name, p in files.items() if name.lower() == FRAMEWORK]
    else:
        files = {p.relative_to(args.app_dir).as_posix(): p for p in args.app_dir.rglob('*')
                 if p.suffix.lower() in ('.dll', '.exe') and p.is_file()}
        frameworks = [p for p in args.app_dir.iterdir() if p.name.lower() == FRAMEWORK and p.is_file()]
    if len(frameworks) > 1 or (args.require_patch and not frameworks):
        parser.exit(1, f'Expected one {FRAMEWORK} in {args.installer or args.app_dir}, found {len(frameworks)}.\n')
    for p in frameworks:
        digest = sha(p)
        try:
            origin = framework_origin(digest, args.require_patch)
        except (OSError, ValueError) as exc:
            parser.exit(1, f'{exc}\n')
        rows.append((p.name, p.stat().st_size, digest, origin))
    for name, p in files.items():
        if p in frameworks:
            continue
        rel = Path(name)
        digest = sha(p)
        rows.append((rel.as_posix(), p.stat().st_size, digest, origin_of(name, p, digest, known)))

    with out.open('w', encoding='utf-8', newline='\n') as f:
        f.write('file\tbytes\tsha256\torigin\n')
        for row in sorted(rows, key=lambda row: Path(row[0])):
            f.write('\t'.join(map(str, row)) + '\n')
    counts = Counter(r[3].split(' ')[0] for r in rows)
    print(f'{len(rows)} binaries -> {out}: {dict(counts)}')


if __name__ == '__main__':
    main()
