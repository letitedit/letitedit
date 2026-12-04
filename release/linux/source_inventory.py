#!/usr/bin/env python3
"""Record the sources of the shared libraries in a finished Linux package, inside its build image."""
import argparse
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from urllib.parse import quote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine_sources  # noqa: E402


NAME = 'LINUX-SOURCES.txt'
COLUMNS = ('Path', 'SHA-256', 'Origin', 'Version', 'Licence', 'Source URL')
FFMPEG_LIBRARY = r'lib(?:avcodec|avdevice|avfilter|avformat|avutil|swresample|swscale|postproc)'
# Filenames installed by the engine's upstream build, with the source keys in its SOURCES.txt.
ENGINE_LIBRARIES = (
    (FFMPEG_LIBRARY + '$', 'FFmpeg', 'GPL-3.0-or-later as built'),
    (r'libmlt', 'mlt', 'LGPL-2.1-or-later / GPL-3.0-or-later (Qt module)'),
    (r'librnnoise', 'rnnoise', 'BSD-3-Clause'),
    (r'libopenblas', 'OpenBLAS', 'BSD-3-Clause'),
    (r'lib(?:whisper|ggml)', 'whisper.cpp', 'MIT'),
    (r'libspatialaudio', 'libspatialaudio', 'LGPL-2.1-or-later'),
    (r'lib(?:webp|sharpyuv)', 'libwebp', 'BSD-3-Clause'),
    (r'libopencv_', 'opencv', 'Apache-2.0'),
    (r'libvmaf', 'vmaf', 'BSD-2-Clause-Patent'),
    (r'libSvtAv1', 'SVT-AV1', 'BSD-3-Clause-Clear with the AOM patent licence'),
    (r'libaom', 'aom', 'BSD-2-Clause with the AOM patent licence'),
    (r'libdav1d', 'dav1d', 'BSD-2-Clause'),
    (r'libzimg', 'zimg', 'WTFPL'),
    (r'librubberband', 'rubberband', 'GPL-2.0-or-later'),
    (r'libvidstab', 'vid.stab', 'GPL-2.0-or-later'),
    (r'libopus', 'opus', 'BSD-3-Clause'),
    (r'libvpx', 'libvpx', 'BSD-3-Clause'),
    (r'libx265', 'x265_git', 'GPL-2.0-or-later'),
    (r'libx264', 'x264', 'GPL-2.0-or-later'),
    (r'libmovit', 'movit', 'GPL'),
)


def library_name(name):
    return bool(re.search(r'\.(?:so(?:\.[^/]+)?|node|wasm)$', name))


@lru_cache(maxsize=None)
def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def matches(binary, original):
    return (original.is_file() and binary.stat().st_size == original.stat().st_size
            and sha256(binary.resolve()) == sha256(original.resolve()))


def command(*args):
    try:
        result = subprocess.run(args, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return ''
    return result.stdout if result.returncode == 0 else ''


def engine_records(path):
    sources, patches = {}, []
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.startswith('mlt patches:'):
            patches = line.split(':', 1)[1].split()
        else:
            match = re.fullmatch(r'(\S+) (https://[^\s@]+) ([a-f0-9]{40})', line)
            if match:
                name, url, revision = match.groups()
                sources[name] = (url, revision)
    if not sources or not patches or any(not re.fullmatch(r'[A-Za-z0-9_.-]+\.patch', p) for p in patches):
        raise ValueError('The engine SOURCES.txt must contain source revisions and the applied MLT patches.')
    return sources, patches


def git_archive(remote, revision):
    base = remote.removesuffix('.git')
    host = urlsplit(base).hostname
    if host == 'github.com':
        return f'{base}/archive/{revision}.tar.gz'
    if host == 'gitlab.com':
        return f'{base}/-/archive/{revision}/{base.rsplit("/", 1)[1]}-{revision}.tar.gz'
    if host == 'bitbucket.org':
        return f'{base}/get/{revision}.tar.gz'
    if host and host.endswith('.googlesource.com'):
        return f'{base}/+archive/{revision}.tar.gz'
    raise ValueError(f'No source archive rule for {host}.')


def engine_component(rel):
    stem = rel.name.split('.so', 1)[0]
    if rel.parts[1:3] == ('lib', 'ladspa'):
        return 'ladspa', 'GPL-2.0-or-later'
    if rel.parts[1:3] == ('lib', 'frei0r-1'):
        return ('bigsh0t' if 'bigsh0t' in stem else 'frei0r'), 'GPL-2.0-or-later'
    for pattern, name, licence in ENGINE_LIBRARIES:
        if re.match(pattern, stem, re.IGNORECASE):
            return name, licence
    raise ValueError('Add the engine component and its licence to ENGINE_LIBRARIES.')


def qt_source(binary, rel, qt):
    folder = {'qt6': 'plugins', 'qml': 'qml'}.get(rel.parts[2])
    original = qt.joinpath(folder, *rel.parts[3:]) if folder else qt / 'lib' / rel.name
    if not matches(binary, original):
        return None
    version = qt.parent.name
    if not re.fullmatch(r'\d+\.\d+\.\d+', version):
        raise ValueError('The Qt prefix must be in its exact version folder.')
    if re.match(r'libicu(?:data|i18n|uc)\.so', rel.name):
        match = re.search(r'\.so\.(\d+)\.(\d+)(?:\.0)?$', original.resolve().name)
        if not match:
            raise ValueError('Cannot establish the exact ICU version from the Qt distribution.')
        major, minor = match.groups()
        return 'ICU (from Qt binaries)', f'{major}.{minor}', 'ICU licence', (
            f'https://github.com/unicode-org/icu/releases/tag/release-{major}-{minor}')
    licence = ('GPL-3.0-only' if 'Qt6Charts' in rel.name or 'QtCharts' in rel.parts
               else 'Qt open source LGPL-3.0 / GPL (component and third-party terms in archive)')
    archive = f'https://download.qt.io/official_releases/qt/{version.rsplit(".", 1)[0]}/{version}'
    return 'Qt official binaries', version, licence, f'{archive}/single/qt-everywhere-src-{version}.tar.xz'


def npm_source(binary, rel):
    # Sharp and its libvips are shipped as separate native packages by npm, outside app/lib.
    index = rel.parts.index('node_modules')
    scope, package = rel.parts[index + 1:index + 3]
    if scope != '@img' or not package.startswith('sharp-'):
        raise ValueError('No source recipe for this native npm library.')
    base = binary.parents[len(rel.parts) - index - 4]
    metadata = json.loads((base / 'package.json').read_text(encoding='utf-8'))
    version = metadata['version']
    repo = 'sharp-libvips' if package.startswith('sharp-libvips-') else 'sharp'
    url = f'https://github.com/lovell/{repo}/archive/refs/tags/v{version}.tar.gz'
    versions = base / 'versions.json'
    if versions.is_file():
        libvips = json.loads(versions.read_text(encoding='utf-8')).get('vips')
        if libvips:
            url += f' https://github.com/libvips/libvips/archive/refs/tags/v{libvips}.tar.gz'
    return f'npm {metadata["name"]}', version, metadata['license'], url


def system_libraries():
    libraries = {}
    for line in command('/sbin/ldconfig', '-p').splitlines():
        match = re.match(r'\s*(\S+) \(.*\) => (/.+)', line)
        if match:
            libraries.setdefault(match[1], []).append(Path(match[2]))
    return libraries


def named_package_paths(name, distro):
    # Private dependencies such as pulseaudio/libpulsecommon aren't in the ldconfig cache.
    if distro in {'ubuntu', 'debian'}:
        found = (line.rpartition(': ')[2] for line in command('dpkg-query', '-S', '*/' + name).splitlines())
        return [Path(path) for path in found if path.startswith('/') and path.rsplit('/', 1)[-1] == name]
    return [Path(path) for path in rpm_paths() if path.rsplit('/', 1)[-1] == name]


@lru_cache(maxsize=1)
def rpm_paths():
    return tuple(path for path in command('rpm', '-qal').splitlines() if path.startswith('/'))


def rpm_source(path, distro):
    fields = command('rpm', '-qf', '--qf', '%{NAME}\t%{VERSION}-%{RELEASE}\t%{SOURCERPM}\t%{LICENSE}',
                     str(path)).split('\t')
    if len(fields) != 4 or not all(fields) or not fields[2].endswith('.src.rpm'):
        return None
    name, binary_version, srpm, licence = fields
    if distro != 'fedora':
        raise ValueError(f'No source archive rule for distribution {distro} (source package {srpm}).')
    package, version, release = srpm.removesuffix('.src.rpm').rsplit('-', 2)
    url = f'https://kojipkgs.fedoraproject.org/packages/{package}/{version}/{release}/src/{srpm}'
    return f'{distro} {package} (binary {name} {binary_version})', f'{version}-{release}', licence, url


def distro_source(binary, paths, distro, copyrights):
    for path in paths:
        if not matches(binary, path):
            continue
        if distro not in {'ubuntu', 'debian'}:
            row = rpm_source(path, distro) or rpm_source(path.resolve(), distro)
            if row:
                return row
            continue
        # A staged SONAME can be a dereferenced copy. Ask dpkg about both spellings (including usr-merge).
        spellings = {str(path), str(path.resolve())}
        spellings.update('/usr' + p if p.startswith('/lib/') else p.removeprefix('/usr') for p in tuple(spellings))
        for line in (line for spelling in sorted(spellings) for line in command('dpkg', '-S', spelling).splitlines()):
            owners, sep, _ = line.rpartition(': ')
            if not sep:
                continue
            for owner in owners.split(', '):
                fields = command('dpkg-query', '-W', '-f=${source:Package}\t${source:Version}\t'
                                 '${binary:Package}\t${Version}\t${db:Status-Status}', owner).split('\t')
                if len(fields) != 5 or fields[4] != 'installed' or not all(fields[:4]):
                    continue
                package, version, name, binary_version, _ = fields
                copyright_path = Path('/usr/share/doc', name.split(':', 1)[0], 'copyright')
                text = copyright_path.read_text(encoding='utf-8', errors='replace')
                if not text.strip():
                    raise ValueError(f'{name} has an empty copyright file.')
                key = f'{name} {binary_version}'
                copyrights[key] = text
                licences = sorted(set(re.findall(r'^License: (.+)$', text, re.M)))
                licence = ' / '.join(licences) or f'See {key} copyright below'
                ver = quote(version, safe='')
                if distro == 'ubuntu':
                    url = f'https://launchpad.net/ubuntu/+source/{package}/{ver}'
                else:
                    url = f'https://snapshot.debian.org/package/{package}/{ver}/'
                return f'{distro} {package} (binary {key})', version, licence, url
    return None


@lru_cache(maxsize=None)
def checkout_revision(checkout):
    return command('git', '-C', str(checkout), 'rev-parse', 'HEAD').strip()


def ffmpeg_version(checkout, name):
    """The full version the FFmpeg source declares for one library (libavcodec/version.h and version_major.h)."""
    text = ''.join(p.read_text(encoding='utf-8', errors='replace')
                   for p in (checkout / name / 'version_major.h', checkout / name / 'version.h') if p.is_file())
    parts = [re.search(rf'#define\s+{name.upper()}_VERSION_{part}\s+(\d+)', text) for part in ('MAJOR', 'MINOR', 'MICRO')]
    if not all(parts):
        raise ValueError(f'The FFmpeg checkout {checkout} does not declare the version of {name}.')
    return '.'.join(str(int(match[1])) for match in parts)


def check_ffmpeg_file(binary, checkout, revision):
    """An FFmpeg library must be the one the recorded FFmpeg source builds. An install over an older FFmpeg leaves
    its fully versioned files (libavcodec.so.63.1.103 beside .102), and both would otherwise get the pinned commit."""
    head = checkout_revision(checkout)
    if head != revision:
        raise ValueError(f'The FFmpeg checkout {checkout} is at {head or "an unreadable revision"}, '
                         f'not the recorded build revision {revision}.')
    installed = binary.resolve(strict=True)
    stem = installed.name.split('.so', 1)[0]
    expected = f'{stem}.so.{ffmpeg_version(checkout, stem)}'
    if installed.name != expected:
        raise ValueError(f'{installed.name} is not the library the recorded FFmpeg source builds ({expected}). '
                         'Reinstall FFmpeg into a clean engine prefix (build-engine.sh ONLY=FFmpeg, or a full build).')


def soname(binary):
    if not shutil.which('readelf'):
        raise ValueError('readelf (binutils) is needed to read the libraries\' SONAMEs.')
    match = re.search(r'\(SONAME\)\s+.*\[(.+)\]', command('readelf', '-d', str(binary)))
    return match[1] if match else None


def check_sonames(libraries):
    """A SONAME may have aliases (links, identical copies) but only one binary in a folder: a second, different file
    for the same SONAME is a stale install and can't be given a source."""
    found = {}
    for binary in libraries:
        if binary.is_symlink() or not binary.is_file() or not re.search(r'\.so(?:\.|$)', binary.name):
            continue
        name = soname(binary)
        if name:
            previous = found.setdefault((binary.parent, name), binary)
            if previous != binary and not matches(previous, binary):
                raise ValueError(f'Two different files for SONAME {name} in {binary.parent}: {previous.name} and '
                                 f'{binary.name}. Install the engine into a clean prefix and stage again.')


def check_engine(prefix, source_list, checkout):
    sources, _ = engine_records(source_list)
    libraries = sorted((prefix / 'lib').glob('*.so*'))
    check_sonames(libraries)
    for binary in libraries:
        if re.fullmatch(FFMPEG_LIBRARY + r'\.so(?:\..+)?', binary.name):
            check_ffmpeg_file(binary, checkout, sources['FFmpeg'][1])


def provenance(binary, rel, a, sources, system, distro, copyrights, editor_revision, release):
    if 'node_modules' in rel.parts:
        return npm_source(binary, rel)
    if rel.parts[:2] == ('app', 'lib'):
        row = qt_source(binary, rel, a.qt_dir)
        if row:
            return row
        if rel.name.startswith('libCuteLogger.so') or rel.name == 'libminimalmediaplugin.so':
            logger = rel.name.startswith('libCuteLogger.so')
            path = ('CuteLogger' if logger else 'MinimalMediaBackend') + '/' + rel.name
            if not matches(binary, a.editor_build / path):
                raise ValueError('The shipped library differs from the editor build.')
            return ('built from source by us (CuteLogger)' if logger else 'built from source by us (editor backend)',
                    editor_revision, 'LGPL-2.1' if logger else 'GPL-3.0-or-later',
                    f'{release}/archive/refs/tags/{a.tag}.tar.gz')
        engine = a.engine_prefix.joinpath(*rel.parts[1:])
        if re.fullmatch(FFMPEG_LIBRARY + r'\.so(?:\..+)?', rel.name) and matches(binary, engine):
            check_ffmpeg_file(engine, a.ffmpeg_checkout, sources['FFmpeg'][1])
        row = distro_source(binary, system.get(rel.name, []), distro, copyrights)
        if not row:
            row = distro_source(binary, named_package_paths(rel.name, distro), distro, copyrights)
        if row:
            return row
        if matches(binary, engine):
            component, licence = engine_component(rel)
            remote, revision = sources[component]
            url = git_archive(remote, revision)
            if component == 'mlt':
                url = (f'{release}/releases/download/{a.tag}/mlt-{revision[:8]}-src.tar.gz '
                       f'{release}/tree/{a.tag}/release/source/mlt-patches')
            elif component == 'opencv':
                url += ' ' + git_archive(*sources['opencv_contrib'])
            return f'built from source by us ({component}, engine SOURCES.txt)', revision, licence, url
    raise ValueError('No matching Qt, distro, editor, engine or npm source.')


def main():
    if len(sys.argv) == 5 and sys.argv[1] == '--check-engine':
        try:
            check_engine(*(Path(path) for path in sys.argv[2:]))
        except (OSError, ValueError, KeyError) as exc:
            raise SystemExit(f'Invalid engine install: {exc}') from exc
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--payload', type=Path, required=True, help='the exact payload/letitedit packed into the .run')
    parser.add_argument('--package', type=Path, required=True, help='the corresponding .run, used only as data')
    parser.add_argument('--tag', required=True, help='public release tag for the editor and patched MLT source URLs')
    parser.add_argument('--repo', default='letitedit/letitedit')
    parser.add_argument('--engine-sources', type=Path, default=Path('/work/engine/SOURCES.txt'))
    parser.add_argument('--engine-prefix', type=Path, default=Path('/work/engine/Shotcut/Shotcut.app'))
    parser.add_argument('--ffmpeg-checkout', type=Path, default=Path('/work/engine/src/FFmpeg'))
    parser.add_argument('--editor-build', type=Path, default=Path('/work/build-editor'))
    parser.add_argument('--editor-ref', help='the built editor commit, if git cannot resolve /editor inside the image')
    parser.add_argument('--qt-dir', type=Path, default=Path(os.environ.get('QTDIR', '/opt/Qt/6.11.2/gcc_64')))
    a = parser.parse_args()
    if not re.fullmatch(r'v[0-9][A-Za-z0-9.+-]*', a.tag) or not re.fullmatch(r'[\w.-]+/[\w.-]+', a.repo):
        parser.error('Use a version tag such as v1.0.0 and a GitHub repository in owner/name form.')
    editor_revision = a.editor_ref or command('git', '-C', '/editor', 'rev-parse', 'HEAD').strip()
    if not re.fullmatch(r'[a-f0-9]{40}', editor_revision):
        parser.error('Give the full editor commit used for the build with --editor-ref.')
    release = f'https://github.com/{a.repo}'
    payload = a.payload.resolve()
    if not payload.is_dir() or not a.package.is_file():
        parser.error('Give the staged payload and the corresponding .run file.')
    sources, patches = engine_records(a.engine_sources)
    copyrights, rows, missing = {}, [], []
    system = system_libraries()
    distro = platform.freedesktop_os_release()['ID']
    binaries = sorted(p for p in payload.rglob('*') if library_name(p.name) and not p.is_dir())
    try:
        check_sonames(binaries)
    except ValueError as exc:
        raise SystemExit(f'No Linux source inventory was written: {exc}') from exc
    for binary in binaries:
        rel = binary.relative_to(payload)
        try:
            resolved = binary.resolve(strict=True)
            if not resolved.is_relative_to(payload) or not resolved.is_file():
                raise ValueError('The shared library target must itself be in the payload.')
            row = [rel.as_posix(), sha256(resolved),
                   *provenance(binary, rel, a, sources, system, distro, copyrights, editor_revision, release)]
            rows.append('\t'.join(' '.join(cell.split()) if '\t' in cell or '\n' in cell else cell for cell in row))
        except (OSError, ValueError, KeyError) as exc:
            missing.append(f'{rel}: {exc}')
    if missing or not rows:
        raise SystemExit('No complete Linux source inventory was written.\n' + '\n'.join(missing))
    out = a.package.with_name(NAME)
    lines = [f'Linux sources for {a.package.name}', f'Package SHA-256: {sha256(a.package.resolve())}',
             engine_sources.note(a.package.name), '\t'.join(COLUMNS), *rows, '', 'Engine SOURCES.txt (from build-engine.sh)',
             *(f'{name} {remote} {rev}' for name, (remote, rev) in sources.items()), 'mlt patches: ' + ' '.join(patches)]
    for key, text in sorted(copyrights.items()):
        lines.extend(['', f'{key} copyright', text.rstrip()])
    temporary = out.with_suffix('.txt.part')
    temporary.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    temporary.replace(out)
    print(f'{out}: {len(rows)} shared library and plugin paths')


if __name__ == '__main__':
    main()
