"""Source packages for the MSYS2 parts of the shipped program files (from app-binaries-manifest.tsv): the DLLs that are
an MSYS2 package's, and the MSYS2 libraries compiled into others (msys2:<package>=<version>).

    python -I msys2_sources.py list             -> msys2-sources.tsv (package, version, licences, source URL, bytes,
                                                   sha256 of the copy in release/sources when it is there) via HEAD.
                                                   The licences are pacman's, or the PKGBUILD's in that copy for a
                                                   package this PC does not have at that version
    python -I msys2_sources.py fetch [<dir>]    -> downloads every source archive missing from <dir> (default
                                                   release/sources, git-ignored), checks its size against the
                                                   server's, and writes msys2-sources.tsv with each one's SHA-256

Both stop on an archive there that is not its package's source at that version with every upstream source inside.

MSYS2 publishes the exact source of every binary package at https://repo.msys2.org/mingw/sources/
(<pkgbase>-<version>.src.tar.zst, containing the PKGBUILD, patches and the upstream source archive). MSYS2 removes
old versions over time, so the archives are kept in release/sources for the release that ships these DLLs; the
manifest (msys2-sources.tsv) is in git.
"""
import csv
import hashlib
import re
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCES = HERE.parent / 'sources'
MANIFEST = HERE / 'app-binaries-manifest.tsv'
PACMAN = r'C:\msys64\usr\bin\pacman.exe'
BASE = 'https://repo.msys2.org/mingw/sources/'
# pkgbase of split packages (pacman -Qi shows no base): source archive name differs from the package name
BASE_FIX = {'mingw-w64-libx264': 'mingw-w64-x264', 'mingw-w64-libwinpthread': 'mingw-w64-winpthreads',
            'mingw-w64-gettext-runtime': 'mingw-w64-gettext', 'mingw-w64-libltdl': 'mingw-w64-libtool',
            'mingw-w64-libgcc': 'mingw-w64-gcc',
            'mingw-w64-libstdc++': 'mingw-w64-gcc', 'mingw-w64-libgomp': 'mingw-w64-gcc',
            'mingw-w64-libgfortran': 'mingw-w64-gcc', 'mingw-w64-libquadmath': 'mingw-w64-gcc'}


def archive_base(package):
    base = package.replace('mingw-w64-x86_64-', 'mingw-w64-')
    return BASE_FIX.get(base, base)


def archive_name(package, version):
    return f'{archive_base(package)}-{version}.src.tar.zst'


def packages():
    pk = set()
    with open(MANIFEST, encoding='utf-8') as f:
        for row in csv.DictReader(f, delimiter='\t'):
            parts = row['origin'].split(' ')
            if parts[0] == 'msys2':
                pk.add((parts[1], parts[2]))
            pk.update(tuple(p[6:].split('=')) for p in parts if p.startswith('msys2:'))
    out = []
    for name, ver in sorted(pk):
        info = subprocess.run([PACMAN, '-Qi', name], capture_output=True, text=True).stdout
        base = next((l.split(':', 1)[1].strip() for l in info.splitlines() if l.startswith('Base')), None)
        have = next((l.split(':', 1)[1].strip() for l in info.splitlines() if l.startswith('Version')), None)
        lic = next((l.split(':', 1)[1].strip() for l in info.splitlines() if l.startswith('Licenses')), '?')
        lic = lic if have == ver else None   # another version's licences prove nothing
        base = archive_base(base or name)
        out.append((name, ver, base, lic, f'{BASE}{base}-{ver}.src.tar.zst'))
    return out


def size(url):
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, method='HEAD'), timeout=60)
        return int(r.headers.get('Content-Length') or 0)
    except Exception as e:  # noqa: BLE001 - report and go on
        return f'ERR {e}'


def recipe_licences(archive):
    """The licences a source archive's PKGBUILD names ('?' without the archive). Text only: nothing in it runs."""
    if not archive.is_file():
        return '?'
    with tarfile.open(archive, 'r:zst') as t:
        for m in t:
            if m.isfile() and m.name.count('/') == 1 and m.name.endswith('/PKGBUILD'):
                text = t.extractfile(m).read().decode('utf-8', 'replace')
                got = re.search(r'^license=\(([^)]*)\)', text, re.M)
                words = re.findall(r"""'([^']*)'|"([^"]*)"|([^\s'"]+)""", got[1]) if got else []
                return '  '.join(a or b or c for a, b, c in words) or '?'
    return '?'


def check_archive(archive, base, version):
    """Stop unless the archive is base's source at that version and holds every source its recipe names (a recipe alone is
    only a link to it). Names and sizes only: nothing in it runs."""
    try:
        with tarfile.open(archive, 'r:zst') as t:
            members = t.getmembers()
            info = [m for m in members if m.name == f'{base}/.SRCINFO']
            text = t.extractfile(info[0]).read().decode('utf-8', 'replace') if info else ''
    except tarfile.TarError as e:
        raise SystemExit(f'{archive} is not a source archive: {e}') from None
    inside = {m.name.split('/')[1] for m in members if m.isfile() and m.size and m.name.startswith(base + '/')}
    said = {k: re.findall(rf'^\s*{k} = (.*)$', text, re.M) for k in ('pkgbase', 'pkgver', 'pkgrel', 'source')}
    if said['pkgbase'] != [base] or [f'{v}-{r}' for v, r in zip(said['pkgver'], said['pkgrel'])] != [version]:
        raise SystemExit(f'{archive} is not {base} {version}')
    names = [s.split('::')[0] if '::' in s else re.sub(r'(\.git)?(#.*)?$', '', s.rsplit('/', 1)[-1]) for s in said['source']]
    missing = sorted(set(names) - inside) or ([] if names else ['any source'])
    if missing:
        raise SystemExit(f"{archive} lacks {', '.join(missing)}")


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def write_manifest(rows, sizes, dest):
    with open(HERE / 'msys2-sources.tsv', 'w', encoding='utf-8', newline='\n') as f:
        f.write('package\tversion\tlicences\tsource_url\tbytes\tsha256\n')
        for name, ver, base, lic, url in rows:
            local = dest / url.rsplit('/', 1)[1]
            if local.is_file():
                check_archive(local, base, ver)
            digest = sha256(local) if local.is_file() else ''
            f.write(f'{name}\t{ver}\t{lic or recipe_licences(local)}\t{url}\t{sizes[url]}\t{digest}\n')


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'list'
    rows = packages()
    dest = Path(sys.argv[2]) if len(sys.argv) > 2 else SOURCES
    sizes = {}
    for url in sorted({r[4] for r in rows}):
        sizes[url] = size(url)
    bad = [u for u, v in sizes.items() if not isinstance(v, int) or v == 0]
    if cmd == 'fetch':
        dest.mkdir(parents=True, exist_ok=True)
        for url in sorted(sizes):
            if url in bad:
                continue
            target = dest / url.rsplit('/', 1)[1]
            if target.is_file() and target.stat().st_size == sizes[url]:
                continue
            print('get', url, flush=True)
            part = target.with_name(target.name + '.part')
            urllib.request.urlretrieve(url, part)
            if part.stat().st_size != sizes[url]:
                raise SystemExit(f'{url}: got {part.stat().st_size} bytes, the server says {sizes[url]}')
            part.replace(target)
    write_manifest(rows, sizes, dest)
    total = sum(v for v in sizes.values() if isinstance(v, int))
    print(f'{len(rows)} packages, {len(sizes)} source archives, {total / 1e6:.0f} MB; missing: {bad or "none"}')
    if bad:
        raise SystemExit(1)
