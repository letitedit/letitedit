#!/usr/bin/env python3
"""The sources of the engine and libraries a Mac package is built with, kept and attached as one tar. No network.

    python3 -I mac_sources.py record [--build /Volumes/letitedit-build]
    python3 -I mac_sources.py tar --version 1.0.0-beta-YYYYMMDD.N --out <folder> [--build ...]
    python3 -I mac_sources.py check --tar <letitedit-...-macos-engine-sources.tar>
    python3 -I mac_sources.py notices [--build ...]

--build is the release build's folder (release/macos/build-release.sh: engine/, deps-src/, cache/dl/, src/); it is
only read. `record` writes mac-sources.tsv beside this script; review and commit it. `tar` makes
letitedit-<version>-macos-engine-sources.tar in <folder>, and `check` reads one back against the record.

What goes in, each checked first:
- every part build-engine.sh fetched (engine/SOURCES.txt), at its commit with its submodules, as
  sources/<part>-<commit>.tar.xz, and the files a part's build fetched and compiled in (fetched/); Linux's
  release/linux/engine_sources.py does the reading and the checks (the checkout is at its commit, its tracked files
  are that commit's, MLT's with letitedit's patches);
- the libraries build-deps.sh builds, as the release tarballs it downloaded (deps/), each against the SHA-256 that
  build-deps.sh pins, and glib's proxy-libintl at the commit its wrap file names;
- letitedit's MLT patches and the Mac build scripts of this checkout, and the editor's scripts/build-shotcut.sh,
  which build-shotcut-edit.py edits.
`notices` writes macos-libraries-NOTICES.txt beside this script from the same sources: every part's and library's own
licence and copyright files (release/macos/package/stage_payload.py ships it as licences/macos-libraries-NOTICES.txt).
Qt 6.11.2 is installed as the Qt Project's own binaries: the record has its source archive's address, not the
archive. Sorted, fixed owner and times: the same sources give the same bytes. Windows and Linux are not touched.
"""
import argparse
import hashlib
import importlib.util
import io
import lzma
import os
from pathlib import Path
import posixpath
import re
import shutil
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def _load(name, path):
    """A private copy of a Linux module: setting the Mac's constants on it changes nothing for Linux."""
    sys.path.insert(0, str(path.parent))   # engine_sources imports ubuntu_sources beside it
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(path.parent))
    return module


es = _load('letitedit_mac_engine_sources', ROOT / 'release' / 'linux' / 'engine_sources.py')
us = es.us
# What a Mac build's checkouts hold beside their tracked files (engine_sources.found_files reads these).
es.NOT_INCLUDED = tuple(n for n in es.NOT_INCLUDED if n[0] != 'bigsh0t') + (
    ('bigsh0t', r'bigsh0t-[0-9.]+-osx\.(?:tar\.gz|zip)'),              # the build's own package
)

RECORD = HERE / 'mac-sources.tsv'
HEADER = 'Platform: macos-arm64'
COLUMNS = es.COLUMNS
KINDS = ('part', 'submodule', 'file', 'link')
SUMS, LIST, README = us.SUMS, 'mac-sources.tsv', 'README.txt'
DEFAULT_BUILD = Path('/Volumes/letitedit-build')
SCRIPTS = tuple(Path('release', 'macos', n) for n in (
    'README.md', 'LAYOUT.md', 'get-qt.sh', 'build-deps.sh', 'build-engine.sh', 'build-shotcut-edit.py',
    'build-editor.sh', 'build-release.sh', 'stage.sh', 'stage_bundle.py', 'render_icon.swift', 'mac_sources.py'))
EDITOR_SCRIPT = es.EDITOR_SCRIPT
DEPS_LINE = 'deps (build-deps.sh):'
# build-deps.sh's own pins: name|file|sha256|address
DEP = re.compile(r'([a-z0-9-]+)\|([A-Za-z0-9._+-]+)\|([0-9a-f]{64})\|(https://\S+)')
NO_SOURCE = {'sdkpc'}    # build-deps.sh writes two pkg-config files for the macOS SDK's own libraries
INTL = 'proxy-libintl'   # glib's subproject: a git checkout at its wrap file's revision
QT = ('Qt 6.11.2', 'https://download.qt.io/archive/qt/6.11/6.11.2/single/qt-everywhere-src-6.11.2.tar.xz',
      'LGPL-3.0-only, GPL-3.0-only (LICENSES/ in the archive)')
README_TEXT = """The sources of the engine and libraries in letitedit's Mac package (Apple chips).

sources/   one .tar.xz per part, at the commit mac-sources.tsv gives, with its git submodules in place: what
           build/build-engine.sh fetches with git, and proxy-libintl, which glib builds as a subproject
fetched/   files a part's build fetches that are not in its repository
deps/      the release tarballs build/build-deps.sh builds, as their makers publish them (it checks each SHA-256)
patches/   letitedit's changes to MLT (git apply, in order, in mlt/); the other parts are built as they are
build/     the Mac build scripts (release/macos in the tools source); build-shotcut.sh is the editor's
           scripts/build-shotcut.sh, which build-shotcut-edit.py edits for the Mac

rnnoise: put fetched/rnnoise_data-<hash>.tar.gz in rnnoise/ (build-engine.sh fetches it otherwise).
opencv: ade is fetched when OpenCV is configured. The modules built here do not use it.
opus: build-engine.sh fetches its model data for autogen.sh. This build has the features that use it switched
off, so it is not here.
glib: put the proxy-libintl source in glib's subprojects/proxy-libintl (build-deps.sh clones it at the commit
glib's wrap file names).
build-deps.sh makes two small edits itself (to sox's configure and lame's symbol list); both are in the script.
Qt 6.11.2 (LGPL-3.0) is the Qt Project's own build for macOS, unchanged; its source is at the address in
mac-sources.tsv.
"""


def tar_name(version):
    if not re.fullmatch(r'[0-9A-Za-z.+-]+', version):
        raise ValueError(f'Bad version {version!r}')
    return f'letitedit-{version}-macos-engine-sources.tar'


def write_list(rows):
    return '\n'.join([HEADER, '\t'.join(COLUMNS), *('\t'.join(r) for r in rows)]) + '\n'


def read_record(path=None):
    lines = (path or RECORD).read_text(encoding='utf-8').splitlines()
    if len(lines) < 2 or lines[0] != HEADER or tuple(lines[1].split('\t')) != COLUMNS:
        raise ValueError('mac-sources.tsv has another header')
    rows = [tuple(line.split('\t')) for line in lines[2:]]
    for row in rows:
        if (len(row) != len(COLUMNS) or row[0] not in KINDS or not all(row) or not es.safe(row[1])
                or (row[0] == 'part' and not es.PART.fullmatch(row[1]))
                or (row[0] in ('part', 'submodule') and not es.COMMIT.fullmatch(row[3]))
                or (row[0] in ('part', 'file') and not (row[5].isdigit() and re.fullmatch('[a-f0-9]{64}', row[6])))
                or (row[0] == 'link' and not row[2].startswith('https://'))):
            raise ValueError(f'mac-sources.tsv has a bad row: {row}')
    if len({row[1] for row in rows}) != len(rows):
        raise ValueError('mac-sources.tsv names something twice')
    return rows


def engine_list(text):
    """es.engine_list of the Mac engine's SOURCES.txt, and the libraries its last line names."""
    lines, deps = [], None
    for line in text.splitlines():
        if line.startswith(DEPS_LINE):
            deps = line[len(DEPS_LINE):].split()
        else:
            lines.append(line)
    if not deps:
        raise ValueError(f'The engine SOURCES.txt has no "{DEPS_LINE}" line.')
    parts, patches = es.engine_list('\n'.join(lines))
    return parts, patches, deps


def pinned(root):
    """{name: (file, sha256, address)} of build-deps.sh."""
    got = {}
    for line in es.lf(root / 'release' / 'macos' / 'build-deps.sh').decode('utf-8').splitlines():
        match = DEP.fullmatch(line.strip())
        if match:
            got[match[1]] = match.groups()[1:]
    if not got:
        raise ValueError('build-deps.sh pins no source')
    return got


def wrap(glib):
    text = (glib / 'subprojects' / f'{INTL}.wrap').read_text(encoding='utf-8')
    url = re.search(r'(?m)^url = (https://\S+)$', text)
    rev = re.search(r'(?m)^revision = ([0-9a-f]{40})$', text)
    if not (url and rev):
        raise ValueError(f'glib: its {INTL}.wrap names no address or revision')
    return url[1], rev[1]


def own_files(root):
    """{path in the tar: bytes} of this checkout's MLT patches and Mac build scripts, and the README."""
    files = {f'patches/mlt/{p.name}': es.lf(p) for p in es.patch_files(root)}
    for path in SCRIPTS:
        if not (root / path).is_file():
            raise ValueError(f'{path.as_posix()} is missing')
        files['build/' + path.name] = es.lf(root / path)
    files[README] = README_TEXT.encode()
    return files


def survey(build, root=ROOT, into=None):
    """Check every source and read it: the record's rows. With `into`, also write the tar's files there."""
    engine, editor = build / 'engine', build / 'src'
    if (engine / 'build-in-progress').exists():
        raise ValueError('The engine build did not finish.')
    parts, patches, deps = engine_list((engine / 'SOURCES.txt').read_text(encoding='utf-8'))
    if patches != [p.name for p in es.patch_files(root)]:
        raise ValueError('The engine was built with other MLT patches than this checkout holds.')
    here = {p.name for p in (engine / 'src').iterdir()} - es.BUILD_FOLDERS
    if here != set(parts):
        raise ValueError('Not the same parts in src and SOURCES.txt: ' + ', '.join(sorted(here ^ set(parts))))
    pins = pinned(root)
    if set(deps) - NO_SOURCE != set(pins):
        raise ValueError('build-deps.sh and the engine SOURCES.txt name other libraries: '
                         + ', '.join(sorted((set(deps) - NO_SOURCE) ^ set(pins))))
    rows = []

    def keep(name, source, path, licence, known=None, data=None):
        if data is None:
            if path.is_symlink() or not path.is_file():
                raise ValueError(f'{name}: {path.name} is missing or not a file')
            data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if known and hashlib.new('sha256' if len(known) == 64 else 'md5', data).hexdigest() != known:
            raise ValueError(f'{name} differs from its recorded hash')
        rows.append(('file', name, source, '-', licence, str(len(data)), digest))
        if into:
            (into / name).parent.mkdir(parents=True, exist_ok=True)
            (into / name).write_bytes(data)

    def part(name, url, commit, folder, patches=()):
        files, submodules = [], []
        es.collect(folder, name, commit, files, submodules, patches)
        fetched = es.found_files(folder, name)
        if name in {f[0] for f in es.FETCHED} and not fetched:
            raise ValueError(f'{name}: the file its build fetches is missing')
        if into:
            out = into / es.member(name, commit)
            out.parent.mkdir(exist_ok=True)
            with lzma.open(out, 'wb', preset=1) as f:
                size, digest = es.write_part(files, f)
        else:
            size, digest = es.write_part(files)
        rows.append(('part', name, url, commit, es.licences(folder, commit), str(size), digest))
        rows.extend(submodules)
        for path, known, address in fetched:
            keep('fetched/' + path.rsplit('/', 1)[-1], address, folder / path,
                 f'see {name}' if name == 'rnnoise' else 'in the archive', known)
        print(name, size, flush=True)

    for name, (url, commit) in sorted(parts.items()):
        part(name, url, commit, engine / 'src' / name, es.patch_files(root) if name == 'mlt' else ())
    for name, (file, sha, url) in sorted(pins.items()):
        keep(f'deps/{file}', url, build / 'cache' / 'dl' / file, 'in the archive', sha)
    url, rev = wrap(build / 'deps-src' / 'glib')
    if INTL in parts:
        raise ValueError(f'{INTL} is also an engine part')
    part(INTL, url, rev, build / 'deps-src' / 'glib' / 'subprojects' / INTL)
    keep(EDITOR_SCRIPT, "the editor's scripts/build-shotcut.sh", None, 'see the editor',
         data=es.lf(editor / 'scripts' / 'build-shotcut.sh'))
    rows.append(('link', QT[0], QT[1], '-', QT[2], '-', '-'))
    return sorted(rows)


def expected(rows, root):
    """{path in the tar: (bytes, sha256)}, where a source's are of the tar inside it; and the files made here."""
    own = own_files(root)
    own[LIST] = write_list(rows).encode()
    members = {name: (len(data), hashlib.sha256(data).hexdigest()) for name, data in own.items()}
    for kind, name, _, commit, _, size, digest in rows:
        if kind in ('part', 'file'):
            path = es.member(name, commit) if kind == 'part' else name
            if path in members or path == SUMS:
                raise ValueError(f'{path} twice')
            members[path] = (int(size), digest)
    return members, own


def make_tar(build, version, out_dir, rows=None, root=ROOT):
    rows = read_record() if rows is None else rows
    members, own = expected(rows, root)
    out = Path(out_dir) / tar_name(version)
    part = out.with_name(out.name + '.part')
    work = Path(tempfile.mkdtemp(prefix='.mac-sources-', dir=out.parent))
    try:
        got = survey(build, root, work)
        if got != rows:
            raise ValueError('Differs from mac-sources.tsv: ' + ', '.join(sorted({r[1] for r in set(got) ^ set(rows)})))
        for name, data in own.items():
            (work / name).parent.mkdir(parents=True, exist_ok=True)
            (work / name).write_bytes(data)
        (work / SUMS).write_bytes(es.sums_text({name: us.sha256(work / name) for name in members}))
        with tarfile.open(part, 'w', format=tarfile.USTAR_FORMAT) as tar:
            for name in sorted([*members, SUMS]):
                info = tarfile.TarInfo(name)
                info.size, info.mtime, info.mode = (work / name).stat().st_size, us.EPOCH, 0o644
                with (work / name).open('rb') as f:
                    tar.addfile(info, f)
        check_tar(part, rows, root)
        os.replace(part, out)
    finally:
        part.unlink(missing_ok=True)
        shutil.rmtree(work)
    return out


def check_tar(path, rows=None, root=ROOT):
    """The tar holds exactly the recorded sources and this checkout's patches and build scripts."""
    members, _ = expected(read_record() if rows is None else rows, root)
    hashes, sums = {}, []

    def same(name, stream):
        if name == SUMS:
            sums.append(stream.read(1 << 20))
            return not stream.read(1)
        raw = es.Counted()

        def read(size):
            data = stream.read(size)
            raw.write(data)
            return data
        if name.startswith('sources/'):
            got = es.unpacked(read, members[name][0])
        else:
            while read(1 << 20):
                pass
            got = (raw.size, raw.digest.hexdigest())
        hashes[name] = raw.digest.hexdigest()
        return got == members[name]

    try:
        us.check_entries(Path(path), {*members, SUMS}, same, LIST)
    except lzma.LZMAError as exc:
        raise ValueError(f'{Path(path).name}: a source is not readable ({exc})') from exc
    if sums != [es.sums_text(hashes)]:
        raise ValueError(f'{Path(path).name}: {SUMS} differs from its files')


NOTICES = HERE / 'macos-libraries-NOTICES.txt'
NOT_SHIPPED = ('deps/cmake-',)              # LLVM's CMake modules: used to build libomp, nothing of them ships
EXTRA_LICENCE = {'freetype': ('docs/FTL.TXT',)}   # LICENSE.TXT names the FreeType License, which is here


def notices(build, rows):
    """The licence and copyright files of every part, submodule and library the record lists, as their makers ship
    them (each text once; a later part with the same text names the first): what the Mac package carries as
    licences/macos-libraries-NOTICES.txt."""
    engine, seen, blocks = build / 'engine' / 'src', {}, []

    def add(title, name, data):
        text = data.decode('utf-8', 'replace').replace('\r\n', '\n').strip('\n')
        digest = hashlib.sha256(text.encode()).hexdigest()
        head = f'==== {title}: {name} ===='
        if digest in seen:
            blocks.append(f'{head}\n(the same text as {seen[digest]} above)\n')
        else:
            seen[digest] = f'{title}: {name}'
            blocks.append(f'{head}\n{text}\n')

    for kind, name, source, commit, licence, _, _ in rows:
        if kind in ('part', 'submodule'):
            folder = (build / 'deps-src' / 'glib' / 'subprojects' / INTL) if name == INTL else engine / name
            names = [] if licence.startswith('(') else licence.split(' ')
            if not names:
                blocks.append(f'==== {name} ({source} at {commit[:12]}) ====\n(no licence file at its top; the '
                              'licence is stated in its files)\n')
            for n in names:     # a file, or a folder of them (LICENSES/)
                for entry in es.git(folder, 'ls-tree', '-r', '-z', commit, '--', n).split(b'\0'):
                    if entry:
                        meta, path = entry.split(b'\t', 1)
                        mode, _, oid = meta.decode().split()
                        if mode in ('100644', '100755'):
                            add(f'{name} ({source} at {commit[:12]})', path.decode('utf-8'),
                                es.git(folder, 'cat-file', 'blob', oid))
        elif kind == 'file' and name.startswith('deps/') and not name.startswith(NOT_SHIPPED):
            lib = name[len('deps/'):]
            found = 0
            with tarfile.open(build / 'cache' / 'dl' / lib) as tar:
                members = {m.name.split('/', 1)[1]: m for m in tar.getmembers()
                           if (m.isfile() or m.issym()) and '/' in m.name}
                short = re.sub(r'-[0-9].*', '', lib).lower()
                wanted = sorted(n for n in members if ('/' not in n and es.LICENCE.fullmatch(n))
                                or (n.startswith('LICENSES/') and n.count('/') == 1))
                for n in wanted + [n for n in EXTRA_LICENCE.get(short, ()) if n in members]:
                    member = members[n]
                    if member.issym():      # COPYING -> LICENSES/<one of them>: that text, named here as a link
                        target = posixpath.normpath(posixpath.join(posixpath.dirname(n), member.linkname))
                        blocks.append(f'==== {lib} ({source}): {n} ====\n(a link to {target}, below)\n')
                        continue
                    add(f'{lib} ({source})', n, tar.extractfile(member).read())
                    found += 1
            if not found:
                raise ValueError(f'{lib}: no licence file at its top')
    head = ('Notices of the engine parts and libraries in letitedit\'s Mac package (Apple chips)\n\n'
            'Each part\'s and library\'s own licence and copyright files, as their makers ship them, from the sources '
            'listed in\nmac-sources.tsv (release/macos/mac_sources.py notices). Their source is attached to each Mac '
            'release, in\nletitedit-<version>-macos-engine-sources.tar. Qt 6.11.2 is the Qt Project\'s own build '
            '(LGPL-3.0; licences/LGPL-3.0.txt).\n')
    return head + '\n' + '\n'.join(blocks)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('action', choices=('record', 'tar', 'check', 'notices'))
    parser.add_argument('--build', type=Path, default=DEFAULT_BUILD, help='the release build folder (only read)')
    parser.add_argument('--tools', type=Path, default=ROOT, help='the tools checkout the build was made from')
    parser.add_argument('--record', type=Path, default=RECORD)
    parser.add_argument('--version')
    parser.add_argument('--out', type=Path, help='tar: the folder to write it in')
    parser.add_argument('--tar', type=Path, help='check: the tar')
    a = parser.parse_args(argv)
    if (a.action == 'tar' and not (a.version and a.out)) or (a.action == 'check' and not a.tar):
        parser.error('Give --version and --out (tar) or --tar (check)')
    try:
        if a.action == 'record':
            rows = survey(a.build.resolve(), a.tools)
            a.record.write_bytes(write_list(rows).encode('utf-8'))
            print(a.record, len(rows), 'rows')
        elif a.action == 'tar':
            out = make_tar(a.build.resolve(), a.version, a.out, read_record(a.record), a.tools)
            print(out, out.stat().st_size, us.sha256(out))
        elif a.action == 'notices':
            NOTICES.write_bytes(notices(a.build.resolve(), read_record(a.record)).encode('utf-8'))
            print(NOTICES, NOTICES.stat().st_size)
        else:
            check_tar(a.tar, read_record(a.record), a.tools)
            print('ok')
    except (ValueError, OSError) as exc:
        raise SystemExit(f'REFUSED: {exc}') from exc
    return 0


if __name__ == '__main__':
    sys.exit(main())
