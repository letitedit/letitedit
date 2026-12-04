#!/usr/bin/env python3
"""The sources of the engine a Linux package is built with, kept and attached as one tar. No network.

    python3 -I engine_sources.py record --engine <engine> --editor <editor checkout>
    python3 -I engine_sources.py tar --inventory LINUX-SOURCES.txt --engine <engine> --editor <editor checkout>
    python3 -I engine_sources.py check --inventory LINUX-SOURCES.txt
    python3 -I engine_sources.py attach yes|no

<engine> is build-engine.sh's folder (SOURCES.txt, src/<part>); it is only read. `record` writes engine-sources.tsv
beside this script; review and commit it. `tar` makes letitedit-<version>-linux-engine-sources.tar beside the
inventory: each part's recorded commit, its submodules in place, as <part>-<commit>.tar.xz; the files a build fetched
and compiled in; the MLT patches and build scripts of this checkout. Sorted, fixed owner and times, so the same sources
give the same bytes. Contents come from git's objects, not the built folder, so nothing is left out by a project's
export-ignore; the folder is compared with its commit. SHA-256s of .tar.xz files are of the tar inside, so another xz
version changes nothing.

`attach` is the one switch: it rewrites the record's first line and the wording in the notes, the written offer and
BUILD-linux.txt; commit them together. With `no`, no release needs or takes the tar.
"""
import argparse
import hashlib
import io
import lzma
import os
from pathlib import Path
import posixpath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ubuntu_sources as us  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
RECORD = Path(__file__).with_name('engine-sources.tsv')
COLUMNS = ('Kind', 'Name', 'Source', 'Commit', 'Licence files', 'Bytes', 'SHA-256')
SUMS, LIST, README = us.SUMS, 'engine-sources.tsv', 'README.txt'
PART = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]*')
COMMIT = re.compile(r'[a-f0-9]{40}')
PATCHES = Path('release', 'source', 'mlt-patches')
SCRIPTS = tuple(Path('release', 'linux', n) for n in ('Dockerfile', 'build-all.sh', 'build-engine.sh', 'run-in-container.sh'))
HOST_FOLDER = ('/srv' + '/storage/letitedit-linux').encode()   # replaced as make_source_snapshot.py does in the public tree
EDITOR_SCRIPT = 'build/build-shotcut.sh'
BUILD_FOLDERS = {'build-aom'}   # folders of src/ that upstream's script makes and fills itself
# Tracked files the build itself rewrites. MLT is compared with its commit plus the patches instead.
REWRITTEN = {'ladspa': {'metadata/swh-plugins.rdf'}, 'nv-codec-headers': {'Makefile'}}
LICENCE = re.compile(r'(?i).*(?:copying|licen[cs]e|copyright|patents).*')
# Archives and model files found beside the tracked ones: (part, path with the hash in its name, address).
FETCHED = (
    ('rnnoise', r'rnnoise_data-([0-9a-f]{64})\.tar\.gz', 'https://media.xiph.org/rnnoise/models/{name}'),
    ('opencv', r'\.cache/ade/([0-9a-f]{32})-(?P<plain>v[0-9.a-z]+\.zip)', 'https://github.com/opencv/ade/archive/{plain}'),
)
NOT_INCLUDED = (
    ('rnnoise', r'models/[^/]+\.pth'),                  # unpacked from rnnoise_data
    ('opencv', r'\.cache/ippicv/.*'),                   # Intel IPP, a binary
    ('opus', r'opus_data-[0-9a-f]+\.tar\.gz|dnn/models/[^/]+\.pth'),   # fetched, not compiled in (DRED, OSCE, PLC off)
    ('bigsh0t', r'bigsh0t-[0-9.]+-linux\.(?:tar\.gz|zip)'),            # the build's own packages
    ('FFmpeg', r'fftools/resources/graph\.(?:css\.min|html)\.gz'),     # made from the tree's own files
)
SUSPECT = re.compile(r'.*(?:/|\.(?:tar(?:\.\w+)?|tgz|tbz2?|txz|zip|gz|xz|bz2|zst|7z|whl|jar|pth|onnx|h5|gguf|safetensors))')

README_TEXT = """The sources of the engine in letitedit's Linux package.

sources/   one .tar.xz per part, at the commit engine-sources.tsv gives, with its git submodules in place
fetched/   files a part's build fetches that are not in its repository
patches/   letitedit's changes to MLT (git apply, in order, in mlt/); the other parts are built as they are
build/     the build scripts; build-shotcut.sh is the editor's scripts/build-shotcut.sh, which build-engine.sh edits

rnnoise: put fetched/rnnoise_data-<hash>.tar.gz in rnnoise/ (its autogen.sh fetches it otherwise).
opencv: ade is fetched when OpenCV is configured. The modules built here do not use it.
opus: its autogen.sh fetches model data. This build has the features that use it switched off, so it is not here.
build-engine.sh expects each source as a git checkout; engine-sources.tsv has each address and commit.
Shotcut's script sets the install folder in nv-codec-headers' Makefile, and ladspa's build rewrites
metadata/swh-plugins.rdf. Both are here as in their commits.
"""
# (file, its words when attached, its words when not): `attach` swaps them.
TEXTS = (
    ('release/public-repo/notes-linux.md',
     "The sources of the engine built for this package (FFmpeg, OpenCV, x264, x265, MLT with Glaxnimate and the other parts),\n"
     "with the MLT patches and build scripts, are attached in one file:\n"
     "[{engine_sources}](https://github.com/{repo}/releases/download/{tag}/{engine_sources}).\n",
     "A linked archive doesn't hold a project's submodules (zimg, gopro2gpx, MLT's Glaxnimate) or RNNoise's model data.\n"
     "Glaxnimate is also in `{shotcut_src}`.\n"),
    ('release/source/WRITTEN-OFFER-linux.txt',
     "The engine's sources (FFmpeg, OpenCV, x264, x265, MLT with Glaxnimate and the other parts built for\n"
     "this package), with the MLT patches and build scripts, are attached in one tar.\n",
     "A linked archive does not hold a project's submodules (zimg, gopro2gpx, MLT's Glaxnimate) or RNNoise's\n"
     "model data.\n"),
    ('release/public-repo/BUILD-linux.txt',
     "The engine's sources at their recorded commits, with their submodules, the MLT patches and the build scripts, are\n"
     "attached in one tar.\n",
     "The engine's sources are linked; a linked archive holds neither submodules (zimg, gopro2gpx, MLT's Glaxnimate) nor\n"
     "RNNoise's model data.\n"),
)


def tar_name(package):
    return us.tar_name(package).replace('-ubuntu-sources.tar', '-engine-sources.tar')


def note(package):
    """The inventory's line about where its sources are."""
    if not attached():
        return us.note(package)
    return us.note(package, engine="The engine's sources (every row whose origin ends with 'engine SOURCES.txt)') are "
                                   f'attached in {tar_name(package)}. ')


def record_lines(path=None):
    lines = (path or RECORD).read_text(encoding='utf-8').splitlines()
    if len(lines) < 2 or lines[0] not in ('Attached: yes', 'Attached: no') or tuple(lines[1].split('\t')) != COLUMNS:
        raise ValueError('engine-sources.tsv has another header')
    return lines


def attached(path=None):
    return record_lines(path)[0] == 'Attached: yes'


def safe(name):
    return '\\' not in name and not any(p in ('', '.', '..', '.git') for p in name.split('/'))


def read_record(path=None):
    rows = [tuple(line.split('\t')) for line in record_lines(path)[2:]]
    for row in rows:
        if (len(row) != len(COLUMNS) or row[0] not in ('part', 'submodule', 'file') or not all(row) or not safe(row[1])
                or (row[0] == 'part' and not PART.fullmatch(row[1]))
                or (row[0] != 'file' and not COMMIT.fullmatch(row[3]))
                or (row[0] != 'submodule' and not (row[5].isdigit() and re.fullmatch('[a-f0-9]{64}', row[6])))):
            raise ValueError(f'engine-sources.tsv has a bad row: {row}')
    if len({row[1] for row in rows}) != len(rows):
        raise ValueError('engine-sources.tsv names something twice')
    return rows


def write_list(rows, on=True):
    return '\n'.join([f'Attached: {"yes" if on else "no"}', '\t'.join(COLUMNS), *('\t'.join(r) for r in rows)]) + '\n'


def engine_list(text, start=None):
    """({part: (address, commit)}, [patch names]) of a SOURCES.txt, or of the inventory's copy of one."""
    lines = text.splitlines()
    if start:
        if start not in lines:
            raise ValueError('The inventory has no engine SOURCES.txt.')
        lines = lines[lines.index(start) + 1:]
    parts, patches = {}, None
    for line in lines:
        if not line:
            break
        if line.startswith('#'):
            continue
        if line.startswith('mlt patches:'):
            patches = line.split(':', 1)[1].split()
            continue
        match = re.fullmatch(r'(\S+) (https://[^\s@]+) ([a-f0-9]{40})', line)
        if not match or not PART.fullmatch(match[1]) or match[1] in parts:
            raise ValueError(f'Bad line in the engine SOURCES.txt: {line}')
        parts[match[1]] = match.groups()[1:]
    if not parts or patches is None:
        raise ValueError('The engine SOURCES.txt names no part or no patches.')
    return parts, patches


def command(folder, *args):
    return ['git', '-C', str(folder), '-c', 'core.fsmonitor=false', '-c', 'core.autocrlf=false', *args]


def settings(env=None):
    """Read only: no index refresh, no fetch of a missing object, no replaced objects."""
    clean = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    clean.update(GIT_OPTIONAL_LOCKS='0', GIT_NO_LAZY_FETCH='1', GIT_NO_REPLACE_OBJECTS='1', **(env or {}))
    return {'env': clean, 'creationflags': getattr(subprocess, 'CREATE_NO_WINDOW', 0)}


def git(folder, *args, data=None, env=None):
    got = subprocess.run(command(folder, *args), input=data, capture_output=True, **settings(env))
    if got.returncode:
        raise ValueError(f'{Path(folder).name}: git {args[0]}: {got.stderr.decode(errors="replace").strip()}')
    return got.stdout


def check_folder(folder, name, commit, patches=()):
    """The checkout is at the commit and its tracked files are that commit's, with the patches applied."""
    if folder.is_symlink() or not (folder / '.git').exists():
        raise ValueError(f'{name}: its source is not in {folder.parent}')
    if git(folder, 'rev-parse', 'HEAD').decode().strip() != commit:
        raise ValueError(f'{name}: its checkout is not at {commit}')
    with tempfile.TemporaryDirectory() as tmp:     # a fresh index: the checkout is only read
        env = {'GIT_INDEX_FILE': str(Path(tmp, 'index'))}
        git(folder, 'read-tree', commit, env=env)
        # submodules are checked one by one
        changed = git(folder, 'diff', '--name-only', '-z', '--no-renames', '--ignore-submodules=all', env=env).decode()
    changed = set(changed.split('\0')) - {''}
    if patches:
        wanted = patched(folder, commit, patches)
        for path, data in wanted.items():
            if (folder / path).is_file() and (folder / path).read_bytes() == data:
                changed.discard(path)
            else:
                changed.add(path)
    if name == 'nv-codec-headers' and 'Makefile' in changed:
        was = git(folder, 'cat-file', 'blob', f'{commit}:Makefile').decode()
        now = (folder / 'Makefile').read_text(encoding='utf-8')
        if re.sub(r'(?m)^PREFIX = \S+$', 'PREFIX = /usr/local', now) != was:
            raise ValueError(f'{name}: its Makefile has another change than the install folder')
    changed -= REWRITTEN.get(name, set())
    if changed:
        raise ValueError(f'{name}: differs from its commit: ' + ', '.join(sorted(changed)[:10]))


def patched(folder, commit, patches):
    """{path: bytes} of the commit's files that the patches change, with them applied. Not in the checkout's own
    store: git would touch the objects it already has there."""
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        for number, patch in enumerate(patches):
            (home / f'{number}.patch').write_bytes(lf(patch))
        work = home / 'work'
        work.mkdir()
        names, env = set(), {'GIT_CEILING_DIRECTORIES': tmp}      # a plain folder, in no repository
        for number in range(len(patches)):
            for row in git(work, 'apply', '--numstat', '-z', f'../{number}.patch', env=env).decode().split('\0'):
                if row:
                    path = row.split('\t')[2]
                    if not path or not safe(path):
                        raise ValueError(f'{Path(folder).name}: a patch changes an unsafe path or renames a file')
                    if path not in names:
                        names.add(path)
                        (work / path).parent.mkdir(parents=True, exist_ok=True)
                        (work / path).write_bytes(git(folder, 'cat-file', 'blob', f'{commit}:{path}'))
            git(work, 'apply', f'../{number}.patch', env=env)
        return {path: (work / path).read_bytes() for path in names if (work / path).is_file()}


def found_files(folder, name):
    """[(path, hash in its name, address)] of the fetched files that go in; an unknown one stops it."""
    found = []
    for path in git(folder, 'ls-files', '-o', '-z').decode().split('\0'):
        if not SUSPECT.fullmatch(path) or any(n == name and re.fullmatch(p, path) for n, p in NOT_INCLUDED):
            continue
        for part, pattern, address in FETCHED:
            match = re.fullmatch(pattern, path)
            if part == name and match:
                found.append((path, match[1], address.format(name=path.rsplit('/', 1)[-1], **match.groupdict())))
                break
        else:
            raise ValueError(f'{name}: holds {path}, which is not in its repository: say in engine_sources.py what it is')
    return found


def tree(folder, commit):
    for entry in git(folder, 'ls-tree', '-r', '-z', commit).split(b'\0'):
        if entry:
            meta, path = entry.split(b'\t', 1)
            mode, _, oid = meta.decode().split()
            path = path.decode('utf-8')
            if not safe(path):
                raise ValueError(f'{Path(folder).name}: unsafe path {path!r}')
            yield mode, oid, path


class Blobs:
    """The contents of one checkout's files, each compared with its git name."""

    def __init__(self, folder):
        self.proc = subprocess.Popen(command(folder, 'cat-file', '--batch'), stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, **settings())

    def read(self, oid):
        self.proc.stdin.write(oid.encode() + b'\n')
        self.proc.stdin.flush()
        head = self.proc.stdout.readline().split()
        if len(head) != 3 or head[1] != b'blob':
            raise ValueError(f'git has no file {oid}')
        data = self.proc.stdout.read(int(head[2]))
        self.proc.stdout.read(1)
        if hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest() != oid:
            raise ValueError(f'git object {oid} is damaged')
        return data

    def close(self):
        self.proc.stdin.close()
        self.proc.stdout.close()
        self.proc.wait()


def collect(folder, name, commit, files, submodules, patches=()):
    """Check one checkout and add its files, and its submodules': [(path in the part's tar, mode, checkout, object)]."""
    check_folder(folder, name, commit, patches)
    entries = list(tree(folder, commit))
    if not entries:
        raise ValueError(f'{name}: the commit holds no files')
    for mode, oid, path in entries:
        inner, at = f'{name}/{path}', folder / path
        if mode == '160000':
            if at.is_symlink() or not (at / '.git').exists():
                raise ValueError(f'{inner}: the submodule is empty')
            if found_files(at, inner):
                raise ValueError(f'{inner}: a fetched file in a submodule')
            url = git(at, 'config', '--get', 'remote.origin.url').decode().strip()
            collect(at, inner, oid, files, submodules)
            submodules.append(('submodule', inner, url, oid, licences(at, oid), '-', '-'))
        elif mode in ('100644', '100755', '120000'):
            files.append((inner, mode, folder, oid))
        else:
            raise ValueError(f'{inner} has mode {mode}')


def licences(folder, commit):
    names = git(folder, 'ls-tree', '--name-only', '-z', commit).decode().split('\0')
    return ' '.join(sorted(n for n in names if LICENCE.fullmatch(n))) or '(none at the top; see its files)'


class Counted:
    """Passes bytes on, counting and hashing them."""

    def __init__(self, out=None):
        self.out, self.size, self.digest = out, 0, hashlib.sha256()

    def write(self, data):
        self.size += len(data)
        self.digest.update(data)
        return self.out.write(data) if self.out else len(data)


def write_part(files, out=None):
    """One part's tar: (bytes, sha256). Symlinks must stay inside it."""
    counted, blobs = Counted(out), {}
    try:
        with tarfile.open(fileobj=counted, mode='w|', format=tarfile.PAX_FORMAT) as tar:
            for name, mode, folder, oid in sorted(files):
                if folder not in blobs:
                    blobs[folder] = Blobs(folder)
                data = blobs[folder].read(oid)
                info = tarfile.TarInfo(name)
                info.mtime, info.mode = us.EPOCH, 0o755 if mode == '100755' else 0o644
                if mode == '120000':
                    info.type, info.linkname = tarfile.SYMTYPE, data.decode('utf-8')
                    target = posixpath.normpath(posixpath.join(posixpath.dirname(name), info.linkname))
                    if info.linkname.startswith('/') or '\\' in info.linkname or target.split('/')[0] != name.split('/')[0]:
                        raise ValueError(f'{name}: the link leads out of its part')
                    tar.addfile(info)
                else:
                    info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))
    finally:
        for blob in blobs.values():
            blob.close()
    return counted.size, counted.digest.hexdigest()


def lf(path):
    """A text file's bytes with LF ends (a Windows checkout may hold CRLF)."""
    return path.read_bytes().replace(b'\r\n', b'\n')


def patch_files(root):
    return sorted((root / PATCHES).glob('*.patch'))


def own_files(root):
    """{path in the tar: bytes} of this checkout's patches and build scripts, and the README."""
    files = {f'patches/mlt/{p.name}': lf(p) for p in patch_files(root)}
    for path in SCRIPTS:
        if not (root / path).is_file():
            raise ValueError(f'{path.as_posix()} is missing')
        files['build/' + path.name] = lf(root / path).replace(HOST_FOLDER, b'$HOME/letitedit-build')
    files[README] = README_TEXT.encode()
    return files


def member(name, commit):
    return f'sources/{name}-{commit[:12]}.tar.xz'


def survey(engine, editor, root, into=None):
    """Check every part and read it: the record's rows. With `into`, also write the tar's files there."""
    if (engine / 'build-in-progress').exists():
        raise ValueError('The engine build did not finish.')
    parts, patches = engine_list((engine / 'SOURCES.txt').read_text(encoding='utf-8'))
    if patches != [p.name for p in patch_files(root)]:
        raise ValueError('The engine was built with other MLT patches than this checkout holds.')
    here = {p.name for p in (engine / 'src').iterdir()} - BUILD_FOLDERS
    if here != set(parts):
        raise ValueError('Not the same parts in src and SOURCES.txt: ' + ', '.join(sorted(here ^ set(parts))))
    rows = []

    def keep(name, source, path, licence, known=None):
        if path.is_symlink() or not path.is_file():
            raise ValueError(f'{name}: {path.name} is missing or not a file')
        data = lf(path) if name == EDITOR_SCRIPT else path.read_bytes()
        if known and hashlib.new('sha256' if len(known) == 64 else 'md5', data).hexdigest() != known:
            raise ValueError(f'{name} differs from the hash in its name')
        rows.append(('file', name, source, '-', licence, str(len(data)), hashlib.sha256(data).hexdigest()))
        if into:
            (into / name).parent.mkdir(parents=True, exist_ok=True)
            (into / name).write_bytes(data)

    for name, (url, commit) in sorted(parts.items()):
        folder, files, submodules = engine / 'src' / name, [], []
        collect(folder, name, commit, files, submodules, patch_files(root) if name == 'mlt' else ())
        fetched = found_files(folder, name)
        if name in {f[0] for f in FETCHED} and not fetched:
            raise ValueError(f'{name}: the file its build fetches is missing')
        if into:
            out = into / member(name, commit)
            out.parent.mkdir(exist_ok=True)
            with lzma.open(out, 'wb', preset=1) as f:
                size, digest = write_part(files, f)
        else:
            size, digest = write_part(files)
        rows.append(('part', name, url, commit, licences(folder, commit), str(size), digest))
        rows.extend(submodules)
        for path, known, address in fetched:
            keep('fetched/' + path.rsplit('/', 1)[-1], address, folder / path,
                 f'see {name}' if name == 'rnnoise' else 'in the archive', known)
        print(name, size, flush=True)
    keep(EDITOR_SCRIPT, "the editor's scripts/build-shotcut.sh", editor / 'scripts' / 'build-shotcut.sh', 'see the editor')
    return sorted(rows)


def expected(inventory_text, rows, root):
    """{path in the tar: (bytes, sha256)}, where a source's are of the tar inside it; and the files made here."""
    parts, patches = engine_list(inventory_text, 'Engine SOURCES.txt (from build-engine.sh)')
    have = {r[1]: (r[2], r[3]) for r in rows if r[0] == 'part'}
    if have != parts:
        wrong = sorted(n for n in set(have) | set(parts) if have.get(n) != parts.get(n))
        raise ValueError('engine-sources.tsv and the inventory differ on: ' + ', '.join(wrong))
    if patches != [p.name for p in patch_files(root)]:
        raise ValueError('The inventory names other MLT patches than this checkout holds.')
    own = own_files(root)
    own[LIST] = write_list(rows).encode()
    members = {name: (len(data), hashlib.sha256(data).hexdigest()) for name, data in own.items()}
    for kind, name, _, commit, _, size, digest in rows:
        if kind != 'submodule':
            path = member(name, commit) if kind == 'part' else name
            if path in members or path == SUMS:
                raise ValueError(f'{path} twice')
            members[path] = (int(size), digest)
    return members, own


def sums_text(hashes):
    return ''.join(f'{hashes[name]}  {name}\n' for name in sorted(hashes)).encode()


def make_tar(inventory, engine, editor, rows=None, root=ROOT):
    text = inventory.read_text(encoding='utf-8')
    rows = read_record() if rows is None else rows
    members, own = expected(text, rows, root)
    out = inventory.with_name(tar_name(us.package_of(text)))
    part = out.with_name(out.name + '.part')
    work = Path(tempfile.mkdtemp(prefix='.engine-sources-', dir=out.parent))
    try:
        got = survey(engine, editor, root, work)
        if got != rows:
            raise ValueError('Differs from engine-sources.tsv: ' + ', '.join(sorted({r[1] for r in set(got) ^ set(rows)})))
        for name, data in own.items():
            (work / name).parent.mkdir(parents=True, exist_ok=True)
            (work / name).write_bytes(data)
        (work / SUMS).write_bytes(sums_text({name: us.sha256(work / name) for name in members}))
        with tarfile.open(part, 'w', format=tarfile.USTAR_FORMAT) as tar:
            for name in sorted([*members, SUMS]):
                info = tarfile.TarInfo(name)
                info.size, info.mtime, info.mode = (work / name).stat().st_size, us.EPOCH, 0o644
                with (work / name).open('rb') as f:
                    tar.addfile(info, f)
        check_tar(part, text, rows, root)
        os.replace(part, out)
    finally:
        part.unlink(missing_ok=True)
        shutil.rmtree(work)
    return out


def unpacked(read, limit):
    """(bytes, sha256) inside the one xz stream that read(n) gives, or None: more after it, cut short, or past the limit."""
    xz, size, digest = lzma.LZMADecompressor(lzma.FORMAT_XZ), 0, hashlib.sha256()
    while block := read(1 << 20):
        if xz.eof:
            return None
        while True:
            data = xz.decompress(block, 1 << 22)
            block = b''
            size += len(data)
            digest.update(data)
            if size > limit:
                return None
            if xz.eof or (xz.needs_input and len(data) < 1 << 22):
                break
    return (size, digest.hexdigest()) if xz.eof and not xz.unused_data else None


def check_tar(path, inventory_text, rows=None, root=ROOT):
    """The tar holds exactly the recorded sources of the engine the inventory names, and this checkout's build scripts."""
    members, _ = expected(inventory_text, read_record() if rows is None else rows, root)
    hashes, sums = {}, []

    def same(name, stream):
        if name == SUMS:
            sums.append(stream.read(1 << 20))
            return not stream.read(1)
        raw = Counted()

        def read(size):
            data = stream.read(size)
            raw.write(data)
            return data
        if name.startswith('sources/'):
            got = unpacked(read, members[name][0])
        else:
            while read(1 << 20):
                pass
            got = (raw.size, raw.digest.hexdigest())
        hashes[name] = raw.digest.hexdigest()
        return got == members[name]

    try:
        us.check_entries(path, {*members, SUMS}, same, 'engine-sources.tsv')
    except lzma.LZMAError as exc:
        raise ValueError(f'{path.name}: a source is not readable ({exc})') from exc
    if sums != [sums_text(hashes)]:
        raise ValueError(f'{path.name}: {SUMS} differs from its files')


def check_texts(root=ROOT, on=None):
    """The notes, offer and build text say what the switch says."""
    on = attached() if on is None else on
    for name, yes, no in TEXTS:
        text = lf(root / name).decode('utf-8')
        if (text.count(yes), text.count(no)) != ((1, 0) if on else (0, 1)):
            raise ValueError(f'{name} does not say what engine-sources.tsv does ("Attached: {"yes" if on else "no"}"). '
                             'Use engine_sources.py attach yes|no.')


def attach(on, root=ROOT):
    path = root / 'release' / 'linux' / LIST
    if attached(path) == on:
        raise ValueError('It says that already.')
    check_texts(root, not on)
    for name, yes, no in TEXTS:
        data = (root / name).read_bytes()
        old, new = (no, yes) if on else (yes, no)
        text = data.replace(b'\r\n', b'\n').replace(old.encode(), new.encode())
        (root / name).write_bytes(text.replace(b'\n', b'\r\n') if b'\r\n' in data else text)
    path.write_bytes(re.sub(rb'\AAttached: (yes|no)', b'Attached: ' + (b'yes' if on else b'no'), path.read_bytes()))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('action', choices=('record', 'tar', 'check', 'attach'))
    parser.add_argument('answer', nargs='?', choices=('yes', 'no'), help='attach: yes or no')
    parser.add_argument('--inventory', type=Path)
    parser.add_argument('--engine', type=Path)
    parser.add_argument('--editor', type=Path, help='the editor checkout the engine was built with')
    parser.add_argument('--tools', type=Path, default=ROOT, help='the tools checkout the engine was built with')
    parser.add_argument('--record', type=Path, default=RECORD, help='another list file')
    a = parser.parse_args()
    if ((a.action in ('tar', 'check') and not a.inventory) or (a.action in ('record', 'tar') and not (a.engine and a.editor))
            or (a.action == 'attach') != bool(a.answer)):
        parser.error('Give --inventory (tar, check), --engine and --editor (record, tar), or yes or no (attach)')
    try:
        if a.action == 'attach':
            attach(a.answer == 'yes')
        elif a.action == 'record':
            on = attached(a.record) if a.record.exists() else True
            rows = survey(a.engine.resolve(), a.editor.resolve(), a.tools)
            a.record.write_text(write_list(rows, on), encoding='utf-8', newline='\n')
            print(a.record, len(rows), 'rows')
        elif a.action == 'tar':
            out = make_tar(a.inventory, a.engine.resolve(), a.editor.resolve(), read_record(a.record), a.tools)
            print(out, out.stat().st_size, us.sha256(out))
        else:
            text = a.inventory.read_text(encoding='utf-8')
            check_tar(a.inventory.with_name(tar_name(us.package_of(text))), text, read_record(a.record), a.tools)
            print('ok')
    except (ValueError, OSError) as exc:
        raise SystemExit(f'REFUSED: {exc}') from exc


if __name__ == '__main__':
    main()
