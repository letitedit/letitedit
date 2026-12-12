"""The Mac package's Release files, read as data for release/source/make_public_repo.py and publish.py.

- check_package: letitedit-<version>-macos-arm64.dmg and its .sha256 (as release/macos/package/make-dmg.sh writes
  them); on a Mac the image is also attached read-only, without Finder, and every file in it is read by
  release/installer/check_private.py's public rules (nothing in it is run); elsewhere make-dmg.sh's .dmg.checked
  record must name this image's SHA-256 and 0 blocking findings.
- check_engine_sources: letitedit-<version>-macos-engine-sources.tar (release/macos/mac_sources.py) against a
  mac-sources.tsv, and what is ours in it (the README, the record, the build scripts and MLT patches) read for
  private names.
"""
import hashlib
import importlib.util
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PACKAGE = re.compile(r'letitedit-([0-9][A-Za-z0-9.+-]*)-macos-arm64\.dmg')


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check_private = _load('letitedit_mac_check_private', ROOT / 'release' / 'installer' / 'check_private.py')
mac_sources = _load('letitedit_mac_sources', HERE / 'mac_sources.py')


def version_of(name):
    match = PACKAGE.fullmatch(name)
    if not match:
        raise SystemExit('Expected letitedit-<version>-macos-arm64.dmg')
    return match[1]


def sources_name(version):
    return mac_sources.tar_name(version)


def check_package(path, digest, terms_path, read_image=None):
    """The .sha256 beside the image names it with this digest; on a Mac the image's files pass the public leak check.
    Returns the .sha256 file's Release row."""
    path = Path(path)
    version_of(path.name)
    checksum = Path(str(path) + '.sha256')
    if not checksum.is_file():
        raise SystemExit(f'Missing {checksum.name} (release/macos/package/make-dmg.sh writes it beside the image)')
    data = checksum.read_bytes()
    if data.decode('ascii').splitlines() != [f'{digest}  {path.name}']:
        raise SystemExit('The .dmg filename or SHA-256 differs from its .sha256 file')
    personal, brand = check_private.terms(terms_path)
    if not personal:
        raise SystemExit('No private terms for the Mac package check')
    if read_image is None:
        read_image = sys.platform == 'darwin'
    if read_image:
        check_image(path, (personal, brand))
    else:       # a PC can't attach the image: make-dmg.sh's record that its checks passed on this very image
        checked = Path(str(path) + '.checked')
        lines = checked.read_text(encoding='ascii').splitlines() if checked.is_file() else []
        if (len(lines) != 3 or lines[0] != 'letitedit-dmg-checked/1' or lines[1] != f'{digest}  {path.name}'
                or not re.match(r'check_private: \d+ files scanned, 0 blocking, ', lines[2])):
            raise SystemExit(f'REFUSED: no record that make-dmg.sh checked this image ({checked.name}); read it on '
                             'a Mac or make it again with release/macos/package/make-dmg.sh')
        print(f'{path.name}: checked by make-dmg.sh on the build Mac ({lines[2]})')
    return {'name': checksum.name, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(), 'from': str(checksum)}


def check_image(path, term_lists):
    """Attach the image read-only at a private mount point, read every file, detach."""
    mount = Path(tempfile.mkdtemp(prefix='letitedit-dmg-'))
    attach = ['hdiutil', 'attach', '-readonly', '-nobrowse', '-noautoopen', '-noverify', '-mountpoint', str(mount),
              str(path)]
    subprocess.run(attach, check=True, capture_output=True)
    try:
        personal, brand = term_lists
        files = check_private.folder_files(str(mount))
        findings = check_private.scan(files, (personal + check_private.build_user_terms(personal), brand))
        blocking = [f for f in findings if f[0] in ('block', 'temporary')]
        for kind, rel, line, what in blocking[:20]:
            print(f'BLOCK {rel}:{line}: {what}')
        if blocking:
            raise SystemExit(f'REFUSED: the Mac package {path.name}: {len(blocking)} blocking findings')
        if not any(rel.endswith('letitedit.app/Contents/MacOS/letitedit') for _, rel in files):
            raise SystemExit(f'REFUSED: {path.name} holds no letitedit.app')
        print(f'{path.name}: {len(files)} files read, nothing private')
    finally:
        subprocess.run(['hdiutil', 'detach', str(mount)], capture_output=True)
        try:
            mount.rmdir()
        except OSError:
            pass


def check_engine_sources(path, record_bytes, terms_path):
    """The tar holds exactly what the record lists (mac_sources.check_tar), and what is ours in it names no one."""
    path = Path(path)
    with tempfile.TemporaryDirectory() as tmp:
        record = Path(tmp, 'mac-sources.tsv')
        record.write_bytes(record_bytes.replace(b'\r\n', b'\n'))
        try:
            mac_sources.check_tar(path, mac_sources.read_record(record))
        except ValueError as exc:
            raise SystemExit(f'REFUSED: {exc}') from exc
    personal, brand = check_private.terms(terms_path)
    if not personal:
        raise SystemExit('No private terms for the Mac sources check')
    rules, private = check_private.allow_rules(), check_private.private_look_rules()
    with tarfile.open(path) as tar:
        for info in tar:
            if not info.name.startswith(('sources/', 'fetched/', 'deps/')):    # others' files, as they published them
                for kind, name, line, what in check_private.scan_stream(tar.extractfile(info), info.name, personal,
                                                                        brand, rules, private):
                    if kind in ('block', 'temporary'):
                        raise SystemExit(f'REFUSED: {path.name}: {name}:{line}: {what}')
    return path
