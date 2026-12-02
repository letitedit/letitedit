"""Manifest of every binary in the editor folder (C:\\LetItEdit\\app) and where its source comes from.

    python make_binary_manifest.py [app_dir] [out.tsv] [--require-patch 0007]

For each .exe/.dll: SHA-256, size, and the origin:
  msys2 <package> <version>   byte-identical to the file that MSYS2 package installed in C:\\msys64 (source:
                              https://github.com/msys2/MINGW-packages + https://repo.msys2.org/mingw/sources/)
  letitedit-fork             built here from C:\\LetItEdit\\src (letitedit-*.exe)
  mlt-patched                 libmltqt6.dll and libmltplus.dll built from MLT + C:\\LetItEdit\\engine-patches, and
                              libmlt-7.dll with the exact patch set recorded for its hash in framework-patches.json
  shotcut-26.9.27-ci          everything else: shipped in the official Shotcut 26.9.27 Windows build, whose CI builds
                              it from the sources in shotcut-src-26.9.27.txz (FFmpeg, MLT, frei0r, movit, ...)
Read-only: nothing in app_dir is changed.
"""
import argparse
from collections import Counter
import csv
import hashlib
import io
import json
import re
import subprocess
from pathlib import Path

FRAMEWORK = 'libmlt-7.dll'
PATCH_MAP = Path(__file__).with_name('framework-patches.json')
MSYS = Path(r'C:\msys64')
PACMAN = MSYS / 'usr' / 'bin' / 'pacman.exe'
PATCHED = {'libmltqt6.dll', 'libmltplus.dll'}   # in lib\mlt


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


def check_release_manifest(manifest, dll, required):
    """Check the source bundle's row against the DLL letitedit.iss actually includes."""
    if not dll.is_file():
        raise ValueError(f'The Windows installer framework is missing: {dll}')
    digest = sha(dll)
    origin = framework_origin(digest, required)
    content = manifest.read_bytes()
    table = csv.DictReader(io.StringIO(content.decode('utf-8-sig')), delimiter='\t')
    rows = [r for r in table if (r.get('file') or '').lower() == FRAMEWORK]
    if len(rows) != 1 or (rows[0].get('sha256'), rows[0].get('bytes'), rows[0].get('origin')) != (
            digest, str(dll.stat().st_size), origin):
        raise ValueError(f'{manifest.name} does not describe the installer {FRAMEWORK} ({digest}). '
                         'Regenerate it from the matching app folder with make_binary_manifest.py.')
    return content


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


def owner(path):
    try:
        posix = '/' + Path(path).relative_to(MSYS).as_posix()
        r = subprocess.run([str(PACMAN), '-Qqo', posix], capture_output=True, text=True, timeout=60)
        name = r.stdout.strip()
        if not name:
            return '?'
        v = subprocess.run([str(PACMAN), '-Q', name], capture_output=True, text=True, timeout=60).stdout.strip()
        return v or name
    except (OSError, subprocess.SubprocessError):
        return '?'


def main(argv=None):
    parser = argparse.ArgumentParser(description='List Windows binaries and their verified origins.')
    parser.add_argument('app_dir', type=Path, nargs='?', default=Path(r'C:\LetItEdit\app'))
    parser.add_argument('out', type=Path, nargs='?', default=Path(__file__).with_name('app-binaries-manifest.tsv'))
    parser.add_argument('--require-patch', action='append', default=[], help='required framework patch, repeatable')
    args = parser.parse_args(argv)
    rows = []
    frameworks = [p for p in args.app_dir.iterdir() if p.name.lower() == FRAMEWORK and p.is_file()]
    if len(frameworks) > 1 or (args.require_patch and not frameworks):
        parser.exit(1, f'Expected one {FRAMEWORK} in {args.app_dir}, found {len(frameworks)}.\n')
    for p in frameworks:
        digest = sha(p)
        try:
            origin = framework_origin(digest, args.require_patch)
        except (OSError, ValueError) as exc:
            parser.exit(1, f'{exc}\n')
        rows.append((p.name, p.stat().st_size, digest, origin))
    for p in args.app_dir.rglob('*'):
        if p in frameworks or p.suffix.lower() not in ('.dll', '.exe') or not p.is_file():
            continue
        rel = p.relative_to(args.app_dir)
        digest = sha(p)
        if p.name.startswith('letitedit'):
            origin = 'letitedit-fork'
        elif p.name in PATCHED and rel.parts[:2] == ('lib', 'mlt'):
            origin = 'mlt-patched (engine-patches/build_modules.sh: MLT 63218a28 + mlt-patches 0001-0003)'
        else:
            twin = msys_twin(p, rel, digest) if MSYS.exists() else None
            origin = f'msys2 {owner(twin)}' if twin else 'shotcut-26.9.27-ci'
        rows.append((rel.as_posix(), p.stat().st_size, digest, origin))

    with args.out.open('w', encoding='utf-8') as f:
        f.write('file\tbytes\tsha256\torigin\n')
        for row in sorted(rows, key=lambda row: Path(row[0])):
            f.write('\t'.join(map(str, row)) + '\n')
    counts = Counter(r[3].split(' ')[0] for r in rows)
    print(f'{len(rows)} binaries -> {args.out}: {dict(counts)}')


if __name__ == '__main__':
    main()
