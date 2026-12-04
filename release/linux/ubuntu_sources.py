#!/usr/bin/env python3
"""The Ubuntu source packages of the libraries a Linux package copies from Ubuntu, kept and attached as one tar.

    python3 -I ubuntu_sources.py fetch --inventory LINUX-SOURCES.txt --dir <folder> [--go] [--max-bytes N]
    python3 -I ubuntu_sources.py record --dir <folder>
    python3 -I ubuntu_sources.py tar --inventory LINUX-SOURCES.txt --dir <folder>

The folder holds <package>_<version>/ (the version without its epoch, as in Ubuntu's file names) with the .dsc and
every file it names. `fetch` lists, and with --go downloads, what is missing (from Launchpad, https only), one file at
a time, and checks each against the .dsc. `record` writes ubuntu-sources.tsv beside this script from the checked
folder; review and commit it. `tar` makes letitedit-<version>-linux-ubuntu-sources.tar beside the inventory: sorted,
fixed owner and times, so the same files give the same bytes. It refuses when the inventory names a package version
that the record lacks, or a file is missing, added or altered. Nothing in an archive is unpacked or run.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile
import time
from urllib.parse import unquote, urlencode
import urllib.request

RECORD = Path(__file__).with_name('ubuntu-sources.tsv')
COLUMNS = ('Package', 'Version', 'File', 'Bytes', 'SHA-256')
SUMS = 'SHA256SUMS.txt'
EPOCH = 1767225600  # 1 Jan 2026 UTC, for every file in the tar
VERSION = re.compile(r'(?:[0-9]+:)?[0-9][A-Za-z0-9.+~-]*')
ORIGIN = re.compile(r'ubuntu ([a-z0-9][a-z0-9+.-]+) \(binary \S+ \S+\)')


def tar_name(package):
    """The tar's name for a release's .run."""
    match = re.fullmatch(r'letitedit-([0-9][A-Za-z0-9.+-]*)-linux-x86_64\.run', package)
    if not match:
        raise ValueError(f'Not a Linux package name: {package}')
    return f'letitedit-{match[1]}-linux-ubuntu-sources.tar'


def note(package, engine=''):
    """The inventory's line about where its sources are."""
    return (f"Ubuntu's source packages (every row whose origin starts with 'ubuntu') are attached to the same release in "
            f"{tar_name(package)}. {engine}Every other row, Qt's among them, has a link. "
            'For libvips the links are libvips and the repository that packages it, not each part built into it.')


def package_of(inventory_text):
    match = re.match(r'Linux sources for (\S+)\n', inventory_text)
    if not match:
        raise ValueError('Not a LINUX-SOURCES.txt: it does not name its package.')
    return match[1]


def wanted(inventory_text):
    """(source package, version) of every row copied from Ubuntu."""
    found = set()
    for line in inventory_text.splitlines():
        cells = line.split('\t')
        if not line and found:
            break
        if len(cells) == 6 and cells[2].split(' ', 1)[0] in {'ubuntu', 'debian'}:
            match = ORIGIN.fullmatch(cells[2])
            if not match:
                raise ValueError(f'{cells[0]}: no Ubuntu source package in {cells[2]!r}')
            if not VERSION.fullmatch(cells[3]):
                raise ValueError(f'{cells[0]}: bad version {cells[3]!r}')
            found.add((match[1], cells[3]))
    if not found:
        raise ValueError('The inventory names no Ubuntu source package.')
    return sorted(found)


def folder_name(package, version):
    return f'{package}_{version.partition(":")[2] or version}'


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def dsc_files(data, package, version):
    """{name: (bytes, sha256)} of a .dsc, which must be this package's and version's."""
    text = data.decode('utf-8')
    if text.startswith('-----BEGIN PGP SIGNED MESSAGE-----'):
        text = text.split('\n\n', 1)[1].split('\n-----BEGIN PGP SIGNATURE-----', 1)[0]
    for key, value in (('Source', package), ('Version', version)):
        if re.findall(rf'^{key}: *(\S+)\s*$', text, re.M) != [value]:
            raise ValueError(f'{package} {version}: the .dsc has another {key}')
    block = re.search(r'^Checksums-Sha256:[ \t]*\n((?: .+\n?)+)', text, re.M)
    files = {}
    for line in (block[1] if block else '').splitlines():
        digest, size, name = line.split()
        if not re.fullmatch(r'[a-f0-9]{64}', digest) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.+~_-]*', name):
            raise ValueError(f'{package} {version}: bad line in the .dsc: {line}')
        files[name] = (int(size), digest)
    if not any(re.search(r'\.tar\.\w+$', name) for name in files):
        raise ValueError(f'{package} {version}: the .dsc names no source archive')
    return files


def source_files(folder, package, version):
    """Check one package's folder against its .dsc: {name: (bytes, sha256)}, the .dsc itself included."""
    dsc = folder_name(package, version) + '.dsc'
    home = folder / folder_name(package, version)
    if not (home / dsc).is_file():
        raise ValueError(f'{package} {version}: its source is not in {folder}')
    data = (home / dsc).read_bytes()
    files = dsc_files(data, package, version)
    files[dsc] = (len(data), hashlib.sha256(data).hexdigest())
    if {p.name for p in home.iterdir()} != set(files):
        raise ValueError(f'{package} {version}: its folder does not hold exactly the .dsc and the files it names')
    for name, (size, digest) in files.items():
        path = home / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size != size or sha256(path) != digest:
            raise ValueError(f'{package} {version}: {name} differs from the .dsc')
    return files


def read_record(path=None):
    """{(package, version): {name: (bytes, sha256)}}"""
    lines = (path or RECORD).read_text(encoding='utf-8').splitlines()
    if not lines or tuple(lines[0].split('\t')) != COLUMNS:
        raise ValueError('ubuntu-sources.tsv has another header')
    record = {}
    for line in lines[1:]:
        package, version, name, size, digest = line.split('\t')
        files = record.setdefault((package, version), {})
        if name in files:
            raise ValueError(f'ubuntu-sources.tsv names {name} twice')
        files[name] = (int(size), digest)
    return record


def expected(inventory_text, record):
    """{path in the tar: (bytes, sha256)} for an inventory."""
    members, missing = {}, []
    for package, version in wanted(inventory_text):
        files = record.get((package, version))
        if not files or folder_name(package, version) + '.dsc' not in files:
            missing.append(f'{package} {version}')
            continue
        for name, row in files.items():
            members[f'{folder_name(package, version)}/{name}'] = row
    if missing:
        raise ValueError('ubuntu-sources.tsv has no source for: ' + ', '.join(missing))
    sums = ''.join(f'{members[name][1]}  {name}\n' for name in sorted(members)).encode()
    members[SUMS] = (len(sums), hashlib.sha256(sums).hexdigest())
    return members, sums


def make_tar(inventory, folder, record=None):
    text = inventory.read_text(encoding='utf-8')
    record = read_record() if record is None else record
    members, sums = expected(text, record)
    for package, version in wanted(text):
        if source_files(folder, package, version) != record[package, version]:
            raise ValueError(f'{package} {version}: its source differs from ubuntu-sources.tsv')
    out = inventory.with_name(tar_name(package_of(text)))
    part = out.with_name(out.name + '.part')
    with tarfile.open(part, 'w', format=tarfile.USTAR_FORMAT) as tar:
        for name in sorted(members):
            info = tarfile.TarInfo(name)
            info.size, info.mtime, info.mode = members[name][0], EPOCH, 0o644
            with (io.BytesIO(sums) if name == SUMS else (folder / name).open('rb')) as f:
                tar.addfile(info, f)
    try:
        check_tar(part, text, record)
    except ValueError:
        part.unlink()
        raise
    os.replace(part, out)
    return out


def check_tar(path, inventory_text, record=None):
    """The tar holds exactly the recorded source of every Ubuntu package the inventory names."""
    members, _ = expected(inventory_text, read_record() if record is None else record)

    def same(name, stream):
        digest, size = hashlib.sha256(), 0
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
            size += len(block)
        return (size, digest.hexdigest()) == members[name]

    check_entries(path, members, same, 'ubuntu-sources.tsv')


def check_entries(path, names, same, record):
    """The tar holds exactly these names, each with the content same(name, stream) accepts, and nothing else anywhere."""
    seen, infos, extra, end = set(), [], [], 0
    try:
        with tarfile.open(path, 'r:') as tar:
            for info in tar:
                infos.append(info)
                if info.name in seen or info.name not in names or not info.isfile():
                    raise ValueError(f'{path.name}: unexpected entry {info.name}')
                seen.add(info.name)
                if ((info.uid, info.gid, info.uname, info.gname, info.linkname, info.mtime, info.mode, info.pax_headers)
                        != (0, 0, '', '', '', EPOCH, 0o644, {}) or info.offset != end or info.offset_data != end + 512):
                    extra.append(info.name)
                end = info.offset_data + -(-info.size // 512) * 512
                if not same(info.name, tar.extractfile(info)):
                    raise ValueError(f'{path.name}: {info.name} differs from {record}')
    except (tarfile.TarError, OSError) as exc:
        raise ValueError(f'{path.name}: not a readable tar ({exc})') from exc
    if seen != set(names):
        raise ValueError(f'{path.name}: missing ' + ', '.join(sorted(set(names) - seen)[:10]))
    with path.open('rb') as f:     # only zeros after each file's bytes and after the last file
        for info in infos:
            f.seek(info.offset_data + info.size)
            if f.read(-info.size % 512).strip(b'\0'):
                extra.append(info.name)
        f.seek(end)
        if path.stat().st_size - end > 2 * tarfile.RECORDSIZE or f.read().strip(b'\0'):
            extra.append('the end')
    if extra:
        raise ValueError(f'{path.name} holds something besides its files at ' + ', '.join(extra[:10]))


def ask(url):
    if not url.startswith('https://'):
        raise ValueError(f'Not https: {url}')
    request = urllib.request.Request(url, headers={'User-Agent': 'source-fetch/1'})
    response = urllib.request.urlopen(request, timeout=120)
    if not response.url.startswith('https://'):
        raise ValueError(f'Not https: {response.url}')
    return response


def launchpad_files(package, version):
    api = 'https://api.launchpad.net/devel/ubuntu/+archive/primary?'
    with ask(api + urlencode({'ws.op': 'getPublishedSources', 'source_name': package, 'version': version,
                              'exact_match': 'true'})) as r:
        entries = json.load(r)['entries']
    if not entries:
        raise ValueError(f'{package} {version}: Launchpad has no such source')
    with ask(entries[0]['self_link'] + '?ws.op=sourceFileUrls&include_meta=true') as r:
        rows = json.load(r)
    return {unquote(row['url'].rsplit('/', 1)[1]): row for row in rows}


def fetch(inventory, folder, go, max_bytes, keep_free):
    total = 0
    for package, version in wanted(inventory.read_text(encoding='utf-8')):
        home = folder / folder_name(package, version)
        dsc = home.name + '.dsc'
        if home.exists():
            files = source_files(folder, package, version)
            print(package, version, 'here already', len(files), sum(f[0] for f in files.values()), flush=True)
            continue
        rows = launchpad_files(package, version)
        size = sum(row['size'] for row in rows.values())
        total += size
        print(package, version, len(rows), size, flush=True)
        if not go:
            continue
        if total > max_bytes:
            raise ValueError(f'More than {max_bytes} bytes; stopped before {package}')
        if shutil.disk_usage(folder).free - size < keep_free:
            raise ValueError('Not enough free space')
        part = folder / (home.name + '.part')
        shutil.rmtree(part, ignore_errors=True)
        part.mkdir()
        names = [dsc, *sorted(set(rows) - {dsc})]
        known = {}
        for name in names:
            if name not in rows or (known and name not in known):
                if name.endswith('.asc'):  # an upstream signature some listings add without the .dsc naming it
                    continue
                raise ValueError(f'{package} {version}: Launchpad and the .dsc differ on {name}')
            with ask(rows[name]['url']) as r, (part / name).open('wb') as f:
                got = 0
                while block := r.read(1 << 18):
                    got += len(block)
                    if got > rows[name]['size']:
                        raise ValueError(f'{name}: larger than Launchpad says')
                    f.write(block)
            if sha256(part / name) != rows[name]['sha256']:
                raise ValueError(f'{name}: not the SHA-256 Launchpad gives')
            if name == dsc:
                known = dsc_files((part / name).read_bytes(), package, version)
            time.sleep(0.5)
        part.rename(home)
        source_files(folder, package, version)
    print('bytes to fetch' if not go else 'bytes fetched', total)


def write_record(folder, path=None):
    lines = []
    for home in sorted(p for p in folder.iterdir() if p.is_dir()):
        package = home.name.partition('_')[0]
        data = (home / (home.name + '.dsc')).read_text(encoding='utf-8')
        version = re.search(r'^Version: *(\S+)', data, re.M)[1]
        if folder_name(package, version) != home.name:
            raise ValueError(f'{home.name}: the .dsc has version {version}')
        for name, (size, digest) in sorted(source_files(folder, package, version).items()):
            lines.append('\t'.join((package, version, name, str(size), digest)))
    path = path or RECORD
    path.write_text('\n'.join(['\t'.join(COLUMNS), *lines]) + '\n', encoding='utf-8', newline='\n')
    print(path, len(lines), 'files')


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('action', choices=('fetch', 'record', 'tar'))
    parser.add_argument('--inventory', type=Path)
    parser.add_argument('--dir', type=Path, required=True)
    parser.add_argument('--go', action='store_true', help='fetch: really download (without it: list names and sizes)')
    parser.add_argument('--max-bytes', type=int, default=0, help='fetch: the approved total')
    parser.add_argument('--keep-free', type=int, default=30_000_000_000)
    a = parser.parse_args()
    if a.action != 'record' and not a.inventory:
        parser.error('Give --inventory')
    try:
        if a.action == 'fetch':
            fetch(a.inventory, a.dir, a.go, a.max_bytes, a.keep_free)
        elif a.action == 'record':
            write_record(a.dir)
        else:
            out = make_tar(a.inventory, a.dir)
            print(out, out.stat().st_size, sha256(out))
    except (ValueError, OSError) as exc:
        raise SystemExit(f'REFUSED: {exc}') from exc


if __name__ == '__main__':
    main()
