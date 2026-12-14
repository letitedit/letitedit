r"""Local models and data from the letitedit model manifest: what is on this PC, how big, and downloading one from
its origin (the URL in its SOURCE.md record) with every file's size and SHA-256 checked.

    status(id)            -> {'id', 'title', 'present', 'size_bytes', 'missing_bytes', 'size_text', 'missing_text', ...};
                             'earlier_copy' names files of an earlier letitedit's download that are used as they are
    listing(tier=None)    -> [status for every model] (tier: 'gpu8' | 'gpu4' | 'cpu' keeps the ones that tier runs)
    plan(ids)             -> {'models': [...], 'download_bytes', 'download_text', 'disk_free_bytes'} (adds 'requires')
    fetch(ids, progress=None) -> {'fetched': [...], 'already_present': [...]}; raises FetchError (nothing half-written)
    ensure(id)            -> the model's folder when present; else downloads it when settings 'model_downloads' is
                             'auto' (the default), otherwise ('ask' | 'never') raises ModelMissing whose text names
                             the size, origin and how to get it

A file that changes upstream (GeoNames' daily dump) carries check = {'rule': 'rolling', 'first_url_rolling': true, size
range, format}: what arrives is accepted when its hash differs only if it passes that rule (see check_rule), and the
record says so. Every other file, and every fallback_urls address, must match the manifest's size and SHA-256 exactly; one
that doesn't is deleted (FetchError.plain says so in plain words). check = {'rule': 'earlier'} is only about copies already
on this PC under a name in accept_existing (an earlier letitedit's download): they count, as they are, when they pass it.
    remove(id)            -> deletes only the files this module downloaded for it (downloaded.json)

fetch() holds each model's lock while it gets it (letitedit.core.fetch_lock: models/.fetching-<id>.lock), whoever calls
it (setup, the first video's background fetch, a video's first use): another process's download of it is waited for,
then counts as present. downloaded.json is read, changed and written under its own lock (downloaded.json.lock), each
writer with its own temporary file.

Manifest: LETITEDIT_MODEL_MANIFEST, else <models>\manifest.json, else <root>\release\installer\models-manifest.json
(made by release\installer\make_manifest.py from the SOURCE.md files). <root> is the folder above this bridge folder;
<models> = LETITEDIT_MODELS_HOME or <root>\models; vfx\models and maps\ entries go under LETITEDIT_VFX / <root>\vfx
and LETITEDIT_MAPS / <root>\maps. A file is downloaded to <name>.part next to its place, hashed while it streams,
and moved into place only when its size and SHA-256 match the manifest. Zips and .tar.gz files marked extract_to are unpacked beside
them (members checked when the manifest lists them). Hugging Face hub entries are written in the hub cache layout
(hub\models--org--name\snapshots\<revision>\..., refs\main).

Command line (run with the tool server's Python):
    python model_fetch.py list [--tier gpu8|gpu4|cpu]
    python model_fetch.py fetch <id> [<id> ...] [--yes]     shows the sizes and asks first unless --yes
    python model_fetch.py status|verify|remove <id>
"""
from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import tarfile
import uuid
import zipfile
from pathlib import Path

from letitedit.core import windows_trust  # noqa: E402  (a clean PC: Windows checks the certificates)
windows_trust.use()

from letitedit.core import host  # noqa: E402
from letitedit.core import paths as _paths  # noqa: E402  (the install folder and bridge\, wherever this file is)
ROOT = Path(os.path.normpath(os.environ.get('LETITEDIT_ROOT') or _paths.CODE_ROOT))
MODELS_HOME = Path(os.environ.get('LETITEDIT_MODELS_HOME', ROOT / 'models'))
VFX = Path(os.environ.get('LETITEDIT_VFX', ROOT / 'vfx'))
MAPS = Path(os.environ.get('LETITEDIT_MAPS', ROOT / 'maps'))
MANIFEST = os.environ.get('LETITEDIT_MODEL_MANIFEST')
SETTINGS = Path(os.environ.get('LETITEDIT_SETTINGS', ROOT / 'settings.json'))
USER_AGENT = 'letitedit-model-fetch/1'
CHUNK = 1 << 20
WRONG_FILE = ("the file that arrived isn't the exact one letitedit expects, so it was deleted and nothing of it was used; "
              'if trying again gives the same, a newer letitedit may have a new address for it')
NOT_SAVED = ("it couldn't be saved on this PC: the drive is full, or letitedit isn't allowed to write in its models folder; "
             'nothing of it was kept')
UNFINISHED = "it didn't finish; check that this PC is online, then try again"
STALE_S = 6 * 3600      # a temporary file this old belongs to a download that was stopped
GONE = 'its download address no longer has the file; a newer letitedit may have a new address for it'
NO_BUILD_HERE = 'letitedit has no build of it for this system yet, so there is nothing to download'


class FetchError(RuntimeError):
    """Nothing was kept. plain: why, in words for the person, when it isn't simply that the download didn't finish."""

    def __init__(self, message, plain=None):
        super().__init__(message)
        self.plain = plain


class ModelMissing(RuntimeError):
    pass


def human(n):
    for unit, k in (('GB', 1 << 30), ('MB', 1 << 20), ('KB', 1 << 10)):
        if n >= k:
            return f'{n / k:.1f} {unit}'
    return f'{n} bytes'


def manifest_path():
    for p in (MANIFEST, MODELS_HOME / 'manifest.json', ROOT / 'release' / 'installer' / 'models-manifest.json'):
        if p and Path(p).is_file():
            return Path(p)
    raise FileNotFoundError('no model manifest (models\\manifest.json)')


def manifest():
    """The model list. Off Windows an entry's 'linux' or 'macos' goes over it (that system's own files and sizes). On
    macOS an entry with builds per system and none for the Mac is listed as 'unavailable', with no files."""
    m = json.loads(manifest_path().read_text(encoding='utf-8-sig'))
    if os.name != 'nt':
        m['models'] = [host.for_system(e) or
                       {**{k: v for k, v in e.items() if k not in host.SYSTEM_BLOCKS}, 'files': [], 'size_bytes': 0,
                        'unavailable': NO_BUILD_HERE}
                       for e in m.get('models', [])]
    return m


def _unbuilt(e):
    """manifest()'s word that this system has no build of the model, else None."""
    return NO_BUILD_HERE if e.get('unavailable') == NO_BUILD_HERE else None


def entry(model_id):
    for e in manifest()['models']:
        if e['id'] == model_id:
            return e
    raise KeyError(f'unknown model {model_id!r}; known: ' + ', '.join(e['id'] for e in manifest()['models']))


def dest_dir(e):
    d = e['dest'].replace('\\', '/')
    head, _, rest = d.partition('/')
    base = {'models': MODELS_HOME, 'vfx': VFX, 'maps': MAPS}.get(head)
    if base is None:
        return ROOT / d
    return base / rest if rest else base


def file_dir(e):
    if e.get('layout') == 'hf-cache':
        return dest_dir(e) / 'hub' / ('models--' + e['repo'].replace('/', '--')) / 'snapshots' / e['revision']
    return dest_dir(e)


def _present(e, f):
    """The name this file is on this PC under, else None: its size matches the manifest. A file that changes upstream
    (f['check'] rule 'rolling') counts when its size is in the rule's range, under its name or a name in
    f['accept_existing']; with rule 'earlier' the range is for the accept_existing names only. f['unpacked']: a glob under
    extract_to; without a match (never unpacked, or the program is gone) the zip doesn't count."""
    rule = f.get('check') or {}
    if f.get('unpacked') and not any(p.is_file() for p in (file_dir(e) / f['extract_to']).glob(f['unpacked'])):
        return None
    for name in [f['path']] + list(f.get('accept_existing') or []):
        p = file_dir(e) / name
        if not p.is_file():
            continue
        size = p.stat().st_size
        if f.get('bytes') is None or size == f['bytes']:
            return name
        if _by_rule(f, name) and rule.get('bytes_min', 0) <= size <= rule.get('bytes_max', 1 << 62):
            return name
    return None


def _by_rule(f, name):
    """Whether a copy on this PC under this name may differ from the manifest's SHA-256 (its check rule decides)."""
    rule = (f.get('check') or {}).get('rule')
    return rule == 'rolling' or (rule == 'earlier' and name != f['path'])


def check_rule(path, rule):
    """For a file that changes upstream: (ok, reason). Checks the size range and the format:
    'zip' (a readable zip; zip_has: names or *-globs that must be members), 'tsv' (UTF-8 text; at least min_rows
    data lines with at least tsv_fields tab-separated fields, '#' lines skipped), plus for a zip with tsv_member the
    same tsv check on that member."""
    import fnmatch
    size = Path(path).stat().st_size
    lo, hi = rule.get('bytes_min', 0), rule.get('bytes_max', 1 << 62)
    if not lo <= size <= hi:
        return False, f'size {size} outside {lo}..{hi}'

    def tsv_ok(lines):
        n = 0
        for line in lines:
            if not line.strip() or line.startswith('#'):
                continue
            if len(line.rstrip('\r\n').split('\t')) < rule.get('tsv_fields', 2):
                return False, f'a line has fewer than {rule.get("tsv_fields")} tab-separated fields: {line[:80]!r}'
            n += 1
            if n >= rule.get('min_rows', 1) and n >= 200:
                break
        if n < min(rule.get('min_rows', 1), 200):
            return False, f'only {n} data lines'
        return True, 'ok'

    fmt = rule.get('format')
    if fmt == 'zip':
        try:
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
                for want in rule.get('zip_has', []):
                    if not any(fnmatch.fnmatch(n, want) for n in names):
                        return False, f'zip has no {want}'
                if rule.get('tsv_member'):
                    with z.open(rule['tsv_member']) as fh:
                        text = (fh.readline().decode('utf-8') for _ in range(400))
                        ok, why = tsv_ok(l for l in text if l)
                        if not ok:
                            return False, f"{rule['tsv_member']}: {why}"
                bad = z.testzip() if rule.get('test_zip', True) and size < (300 << 20) else None
                if bad:
                    return False, f'zip member {bad} is damaged'
        except (zipfile.BadZipFile, OSError, KeyError, UnicodeDecodeError) as ex:
            return False, f'not a usable zip: {ex}'
    elif fmt == 'tsv':
        try:
            with open(path, encoding='utf-8') as fh:
                ok, why = tsv_ok(fh)
            if not ok:
                return False, why
        except (OSError, UnicodeDecodeError) as ex:
            return False, f'not UTF-8 text: {ex}'
    return True, 'ok'


def _hub_ref(e):
    """A Hugging Face cache's refs/main (the local hub reads it to find the snapshot by name), else None."""
    if e.get('layout') != 'hf-cache':
        return None
    return dest_dir(e) / 'hub' / ('models--' + e['repo'].replace('/', '--')) / 'refs' / 'main'


def _ref_ok(e):
    """True unless the model is a Hugging Face cache whose refs/main doesn't name the manifest's revision."""
    ref = _hub_ref(e)
    if ref is None:
        return True
    try:
        return ref.read_text(encoding='utf-8').strip() == e['revision']
    except OSError:
        return False


def _repairs(model_id):
    """The model's files verify() found damaged: downloaded again by the next fetch, whatever their size says."""
    return set(_record().get(model_id, {}).get('repair', []))


def status(model_id):
    e = entry(model_id) if isinstance(model_id, str) else model_id
    repair = _repairs(e['id'])
    here = [(f, _present(e, f)) for f in e['files']]
    missing = [f for f, name in here if not name or f['path'] in repair]
    mb = sum(f.get('bytes') or 0 for f in missing)
    earlier = [name for f, name in here if name and name != f['path']]
    return {'id': e['id'], 'title': e.get('title'), 'features': e.get('features'), 'tiers': e.get('tiers'),
            'licence': e.get('licence'), 'origin': e.get('origin'),
            'present': not missing and _ref_ok(e) and not _unbuilt(e),
            **({'unavailable': NO_BUILD_HERE} if _unbuilt(e) else {}),
            'size_bytes': e.get('size_bytes'), 'size_text': human(e.get('size_bytes') or 0),
            'missing_bytes': mb, 'missing_text': human(mb), 'folder': str(dest_dir(e)), 'requires': e.get('requires', []),
            **({'earlier_copy': earlier} if earlier else {})}


def listing(tier=None):
    return [status(e) for e in manifest()['models'] if tier is None or tier in (e.get('tiers') or [])]


def _with_requires(ids):
    out = []
    for i in ids:
        for r in entry(i).get('requires', []) + [i]:
            if r not in out:
                out.append(r)
    return out


def plan(ids):
    ids = _with_requires(list(ids))
    st = [status(i) for i in ids]
    need = sum(s['missing_bytes'] for s in st)
    try:
        free = shutil.disk_usage(MODELS_HOME if MODELS_HOME.exists() else MODELS_HOME.anchor or '.').free
    except OSError:
        free = None
    return {'models': st, 'download_bytes': need, 'download_text': human(need), 'disk_free_bytes': free,
            'disk_free_text': human(free) if free is not None else None}


def _sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as fh:
        for b in iter(lambda: fh.read(CHUNK), b''):
            h.update(b)
    return h.hexdigest()


def _download_file(f, target, progress=None, label=''):
    """Download one manifest file. Checked by size + SHA-256; a file whose own address changes upstream (check.rule
    'rolling' with first_url_rolling) and whose hash no longer matches is accepted only when it passes the rule (size range
    + format). Other addresses of the same exact file (fallback_urls) are tried when the first fails. Returns how it was
    checked: 'sha256' | 'rule: ...'."""
    rule = f.get('check') or {}
    urls = [f['url']] + list(f.get('fallback_urls') or [])
    errors = []
    for n, url in enumerate(urls):
        try:
            allow = rule.get('rule') == 'rolling' and rule.get('first_url_rolling') and n == 0
            _download(url, target, f.get('bytes'), f.get('sha256'), progress, label, rule=rule if allow else None)
            if f.get('executable') and os.name != 'nt':
                os.chmod(target, 0o755)      # a program (Windows runs any .exe; Linux needs the bit)
            return 'sha256' if not target.with_name(target.name + '.rule').exists() else \
                target.with_name(target.name + '.rule').read_text(encoding='utf-8')
        except FetchError as ex:
            errors.append(ex)
    raise FetchError(' / '.join(map(str, errors)), next((ex.plain for ex in errors if ex.plain), None))


def _download(url, target, nbytes, sha256, progress=None, label='', rule=None):
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        _clear_stale(target)
    except OSError as ex:
        raise FetchError(f'{label}: {ex}', NOT_SAVED) from ex
    part = _temporary(target)
    note = target.with_name(target.name + '.rule')
    note.unlink(missing_ok=True)
    rolling = (rule or {}).get('rule') == 'rolling'
    h = hashlib.sha256()
    got = 0
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    whole = None
    try:
        with urllib.request.urlopen(req, timeout=60) as r, open(part, 'wb') as out:
            whole = (r.headers.get('Content-Length') or None) if getattr(r, 'headers', None) else None
            while True:
                b = r.read(CHUNK)
                if not b:
                    break
                out.write(b)
                h.update(b)
                got += len(b)
                if progress:
                    progress(label, got, nbytes)
    except Exception as ex:  # noqa: BLE001
        part.unlink(missing_ok=True)
        gone = getattr(ex, 'code', None) in (404, 410)
        raise FetchError(f'{label}: download from {url} failed: {type(ex).__name__}: {ex}',
                         GONE if gone else NOT_SAVED if _not_saved(ex) else None) from ex
    exact = (nbytes is None or got == nbytes) and (not sha256 or h.hexdigest() == sha256)
    if not exact and rolling:
        ok, why = check_rule(part, rule)
        if not ok:
            part.unlink(missing_ok=True)
            raise FetchError(f'{label}: the file from {url} changed upstream (SHA-256 {h.hexdigest()[:16]}...) and '
                             f'does not pass the check for it ({why}); nothing kept')
        _place(part, target)
        note.write_text(f'rule: {got} bytes, SHA-256 {h.hexdigest()} (the manifest has {sha256}); '
                        f'{rule.get("why", "changes upstream")}; checked by size range and format', encoding='utf-8')
        return
    if nbytes is not None and got != nbytes:
        part.unlink(missing_ok=True)
        raise FetchError(f'{label}: {got} bytes received from {url}, the manifest says {nbytes}; nothing kept',
                         # fewer than that server said it would send: a connection that dropped
                         WRONG_FILE if got > nbytes or str(got) == whole else None)
    if sha256 and h.hexdigest() != sha256:
        part.unlink(missing_ok=True)
        raise FetchError(f'{label}: the file from {url} is not the one letitedit expects: SHA-256 {h.hexdigest()} does not '
                         f'match the manifest ({sha256}); it was deleted, nothing kept', WRONG_FILE)
    _place(part, target)


def fetch_zip(url, into, nbytes, sha256, record, origin='', label='', progress=None):
    """A pinned zip that isn't a model (macOS: motion graphics' browser; Windows: Blender for the 3D effects): downloaded
    with its size and SHA-256 checked, unpacked beside `into` (on a Mac by ditto, which keeps the programs' permissions
    and links; on Windows member by member, each checked to land inside), and put in place in one step.
    The folder is noted under `record` in downloaded.json, so remove(record) and the uninstaller take it away again.
    Returns the zip's {'bytes', 'sha256'}."""
    into = Path(into)
    import letitedit.core.cache_budget as cache_budget
    cache_budget.need_room(into.parent, 4 * (nbytes or 0), 'download this program')
    try:
        into.parent.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=f'.{into.name}-', dir=into.parent))
    except OSError as ex:
        raise FetchError(f'{label}: {ex}', NOT_SAVED) from ex
    try:
        packed = work / 'download.zip'
        _download(url, packed, nbytes, sha256, progress, label)
        got = {'bytes': packed.stat().st_size, 'sha256': _sha256(packed)}
        if host.MAC:
            run = subprocess.run(['/usr/bin/ditto', '-x', '-k', str(packed), str(work / 'unpacked')],
                                 capture_output=True, text=True)
            if run.returncode:
                raise FetchError(f"{label}: couldn't be unpacked: {run.stderr.strip()[-300:]}", NOT_SAVED)
        else:       # Windows (Blender for the 3D effects): every member checked to land inside, then unpacked
            (work / 'unpacked').mkdir()
            try:
                _extract(packed, work / 'unpacked', None)
            except OSError as ex:
                raise FetchError(f"{label}: couldn't be unpacked: {ex}", NOT_SAVED) from ex
            packed.unlink()         # the zip's room back before the folder moves into place
        try:
            os.rename(work / 'unpacked', into)
        except OSError as ex:
            if not into.is_dir():           # else: another process put it there first
                raise FetchError(f'{label}: {ex}', NOT_SAVED) from ex
        with _changing_record() as rec:
            rec[record] = {'files': [], 'extracted': [str(into)], 'bytes': got['bytes'],
                           'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'origin': origin, 'checked': {url: 'sha256'}}
        return got
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _temporary(target):
    """This download's own temporary name beside target: another program may be downloading the same file."""
    return target.with_name(f'{target.name}.{uuid.uuid4().hex[:8]}.part')


def _clear_stale(target):
    for p in target.parent.glob(target.name + '*.part'):
        try:
            if time.time() - p.stat().st_mtime > STALE_S:
                p.unlink()
        except OSError:
            pass


def _place(part, target):
    """The finished, checked temporary file under its name. Windows refuses while another program uses the one there:
    the same file then counts."""
    try:
        os.replace(part, target)
    except OSError as ex:
        same = target.is_file() and target.stat().st_size == part.stat().st_size and _sha256(target) == _sha256(part)
        part.unlink(missing_ok=True)
        if not same:
            raise FetchError(f'{target.name}: {ex}', NOT_SAVED) from ex


def _not_saved(ex):
    return (isinstance(ex, OSError) and not isinstance(ex, urllib.error.URLError)
            and ex.errno in (errno.ENOSPC, errno.EACCES, errno.EPERM, errno.EROFS))


def _members(zpath):
    """(kind, [(name, is_dir, mode, opener)]) of a zip or a .tar.gz: what _extract writes, each opener giving its bytes.
    A tar's links, devices and the like are refused: a program archive needs none."""
    if zipfile.is_zipfile(zpath):
        z = zipfile.ZipFile(zpath)
        return z, [(m.filename, m.is_dir(), (m.external_attr >> 16) & 0o777, (lambda m=m: z.open(m)))
                   for m in z.infolist()]
    if tarfile.is_tarfile(zpath):
        t = tarfile.open(zpath, 'r:*')
        out = []
        for m in t.getmembers():
            if not (m.isfile() or m.isdir()):
                raise FetchError(f'{zpath.name}: member {m.name!r} is a link or a special file; nothing was unpacked')
            out.append((m.name, m.isdir(), m.mode & 0o777, (lambda m=m: t.extractfile(m))))
        return t, out
    raise FetchError(f'{zpath.name}: not a zip or tar archive')


def _extract(zpath, into, members):
    into = into.resolve()
    z, items = _members(zpath)
    with z:
        for name, _, _, _ in items:
            out = (into / name).resolve()
            if not (out == into or str(out).startswith(str(into) + os.sep)):
                raise FetchError(f'{zpath.name}: member {name!r} would land outside {into}')
        new = []
        try:
            for name, is_dir, mode, opener in items:   # each file whole or not there: no half program to run
                out = into / name
                if is_dir:
                    out.mkdir(parents=True, exist_ok=True)
                    continue
                out.parent.mkdir(parents=True, exist_ok=True)
                _clear_stale(out)
                part, there = _temporary(out), out.exists()
                try:
                    with opener() as src, open(part, 'wb') as dst:
                        shutil.copyfileobj(src, dst)
                    if os.name != 'nt' and mode & 0o111:
                        os.chmod(part, 0o755)      # a program in a tar keeps its run permission
                    _place(part, out)
                finally:
                    part.unlink(missing_ok=True)
                if not there:
                    new.append(out)
        except BaseException:           # a full disk gets its room back
            for p in new:
                try:
                    p.unlink()
                except OSError:
                    pass
            raise
    for m in members or []:
        p = into / m['path']
        if not p.is_file() or (m.get('sha256') and _sha256(p) != m['sha256']):
            raise FetchError(f'{zpath.name}: extracted {m["path"]} is missing or its SHA-256 does not match')


def _record_path():
    return MODELS_HOME / 'downloaded.json'


def _record():
    p = _record_path()
    try:
        return json.loads(p.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {}


def _save_record(rec):
    p = _record_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f'{p.name}.{os.getpid()}-{uuid.uuid4().hex[:8]}.tmp')     # this writer's own: never another's
    try:
        tmp.write_text(json.dumps(rec, indent=1) + '\n', encoding='utf-8')
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


RECORD_WAIT_S = 120     # a record change takes milliseconds; a holder this long is stuck


@contextlib.contextmanager
def _changing_record():
    """downloaded.json read, changed and written by one process at a time (an OS lock on downloaded.json.lock), so two
    downloads finishing together never lose each other's entries. Yields the record to change; written on the way out
    (not when the block raises)."""
    from letitedit.core import fetch_lock
    p = _record_path()
    with fetch_lock.file_lock(p.with_name(p.name + '.lock'), wait_s=RECORD_WAIT_S, poll_s=0.05,
                              what="the record of letitedit's downloads"):
        rec = _record()
        yield rec
        _save_record(rec)


def fetch(ids, progress=None, waiting=None):
    """Download the models (and what they require) that are not complete on this PC. Short of room on the drive,
    waiting(text) hears that it waits for room (cache_budget.need_room) before anything downloads, and waiting(None)
    once there is room and the download goes on."""
    done, already = [], []
    need = sum(status(i)['missing_bytes'] for i in _with_requires(list(ids)))
    if need:
        import letitedit.core.cache_budget as cache_budget
        for i in _with_requires(list(ids)):         # a download abandoned hours ago may be what makes the room
            e = entry(i)
            for f in e['files']:
                _clear_stale(file_dir(e) / f['path'])
        said = []
        cache_budget.need_room(MODELS_HOME, need, 'download this model',
                               progress=(lambda text: (said.append(text), waiting(text))) if waiting else None)
        if said:
            waiting(None)
    from letitedit.core import fetch_lock
    for i in _with_requires(list(ids)):
        e = entry(i)
        if _unbuilt(e):
            raise FetchError(f'{i}: {NO_BUILD_HERE}', NO_BUILD_HERE)
        # one download of a model at a time across processes (setup, the background fetch, a video): another's is
        # waited for, and then what it got counts as present
        with fetch_lock.held('model', i, what=e.get('title') or i):
            (done if _fetch_one(i, e, progress) else already).append(i)
    return {'fetched': done, 'already_present': already}


def _own(i, e, written=(), extracted=(), checked=None):
    """Record what this fetch placed for model i as letitedit's, at once (a download stopped later still owns it, so an
    uninstall takes it away), and take placed files off the repair list."""
    with _changing_record() as rec:
        old = rec.get(i, {})
        rec[i] = {'files': sorted(set(old.get('files', [])) | set(written)),
                  'extracted': sorted({x for x in old.get('extracted', []) + list(extracted) if x}),
                  'bytes': e.get('size_bytes'), 'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'origin': e.get('origin'),
                  'checked': {**old.get('checked', {}), **(checked or {})}}
        repair = set(old.get('repair', [])) - {f['path'] for f in e['files'] if str(file_dir(e) / f['path']) in written}
        if repair:
            rec[i]['repair'] = sorted(repair)


def _fetch_one(i, e, progress):
    """One model's missing files (and ones verify() found damaged), holding its lock; False when nothing was missing.
    Each file is recorded as letitedit's as soon as it is in place. A Hugging Face cache's refs/main is written last,
    whole (it is what makes the snapshot findable), and put right when it names another revision."""
    repair = _repairs(i)
    missing = [f for f in e['files'] if not _present(e, f) or f['path'] in repair]
    if not missing and _ref_ok(e):
        return False
    extracted = []
    for f in missing:
        target = file_dir(e) / f['path']
        # a zip gets its own name only once it is unpacked: stopped halfway, it counts as missing and is done again
        got = _temporary(target) if f.get('extract_to') else target
        _clear_stale(target)
        try:
            how = _download_file(f, got, progress, f"{i}: {f['path']}")
            got.with_name(got.name + '.rule').unlink(missing_ok=True)
            if f.get('extract_to'):
                into = target.parent / f['extract_to'] if f['extract_to'] != '.' else target.parent
                try:
                    _extract(got, into, f.get('members'))
                except OSError as ex:
                    raise FetchError(f"{i}: {f['path']}: couldn't be unpacked: {ex}", NOT_SAVED) from ex
                _place(got, target)
                extracted.append(str(into) if f['extract_to'] != '.' else None)
        finally:
            if got != target:
                got.unlink(missing_ok=True)
        _own(i, e, [str(target)], extracted[-1:] if f.get('extract_to') else (), {f['path']: how})
    ref = _hub_ref(e)
    if ref is not None and not _ref_ok(e):
        ref.parent.mkdir(parents=True, exist_ok=True)
        part = _temporary(ref)
        try:
            part.write_text(e['revision'], encoding='utf-8')
            os.replace(part, ref)
        finally:
            part.unlink(missing_ok=True)
        _own(i, e, [str(ref)])
    return True


def verify(model_id):
    """Every file of a model hashed against the manifest: {'ok', 'bad': [paths], 'missing': [paths], 'by_rule':
    {path: reason}}. A file that changes upstream (check.rule 'rolling'), or an earlier copy kept under its own name
    (check.rule 'earlier'), whose hash differs passes when it passes its rule (size range + format); it is listed under
    by_rule."""
    e = entry(model_id)
    bad, missing, by_rule = [], [], {}
    for f in e['files']:
        p = next((file_dir(e) / n for n in [f['path']] + list(f.get('accept_existing') or [])
                  if (file_dir(e) / n).is_file()), None)
        if p is None:
            missing.append(f['path'])
        elif f.get('sha256') and _sha256(p) != f['sha256']:
            rule = f.get('check') or {}
            ok, why = check_rule(p, rule) if _by_rule(f, p.name) else (False, 'hash differs')
            if ok:
                by_rule[p.name] = 'size range and format (' + rule.get('why', 'changes upstream') + ')'
            else:
                bad.append(f['path'])
    if not missing and not _ref_ok(e):
        missing.append(_hub_ref(e).relative_to(dest_dir(e)).as_posix())
    if bad:                     # the next fetch downloads these again (their size alone would pass them)
        with _changing_record() as rec:
            r = rec.setdefault(model_id, {'files': [], 'extracted': []})
            r['repair'] = sorted(set(r.get('repair', [])) | set(bad))
    return {'id': model_id, 'ok': not bad and not missing, 'bad': bad, 'missing': missing, 'by_rule': by_rule}


def remove(model_id):
    """Delete what fetch() wrote for this model (never files it did not download)."""
    with _changing_record() as rec:
        r = rec.pop(model_id, None)
    if not r:
        return {'id': model_id, 'removed': [], 'note': 'nothing downloaded by letitedit for this model'}
    gone = []
    for d in r.get('extracted', []):
        if d and Path(d).is_dir():
            shutil.rmtree(d, ignore_errors=True)
            gone.append(d)
    for f in r.get('files', []):
        p = Path(f)
        if p.is_file():
            p.unlink()
            gone.append(f)
    return {'id': model_id, 'removed': gone}


def _setting():
    try:
        return str(json.loads(SETTINGS.read_text(encoding='utf-8-sig')).get('model_downloads', 'auto')).lower()
    except (OSError, ValueError, AttributeError):
        return 'auto'


def ensure(model_id, progress=None, waiting=None):
    """The model's folder when it is on this PC. Otherwise: settings.json model_downloads 'auto' (the default)
    downloads it now; 'ask' and 'never' raise ModelMissing with the size and the way to download it."""
    if _unbuilt(entry(model_id)):
        raise ModelMissing(f"{entry(model_id).get('title') or model_id}: {NO_BUILD_HERE}.")
    p = plan([model_id])
    if not p['download_bytes'] and all(s['present'] for s in p['models']):
        return Path(status(model_id)['folder'])
    if _setting() == 'auto':
        fetch([model_id], progress, waiting)
        return Path(status(model_id)['folder'])
    s = status(model_id)
    raise ModelMissing(
        f"{s['title']} ({p['download_text']} to download) is not on this PC. It comes from {s['origin']} "
        f"({s['licence']}). Download it with the setup window, or: python {Path(__file__).name} fetch {model_id}")


def _progress(label, got, total):
    pct = f'{100 * got / total:5.1f}%' if total else ''
    sys.stdout.write(f'\r  {label[:60]:<60} {human(got):>9} {pct}')
    sys.stdout.flush()
    if total and got >= total:
        sys.stdout.write('\n')


def main(argv):
    if not argv or argv[0] in ('-h', '--help'):
        print(__doc__)
        return 0
    cmd, rest = argv[0], argv[1:]
    yes = '--yes' in rest
    rest = [a for a in rest if a != '--yes']
    if cmd == 'list':
        tier = rest[rest.index('--tier') + 1] if '--tier' in rest else None
        for s in listing(tier):
            kept = f" (an earlier copy: {', '.join(s['earlier_copy'])})" if s.get('earlier_copy') else ''
            print(f"{s['id']:<28} {s['size_text']:>9}  {'on this PC' if s['present'] else 'not downloaded':<15} "
                  f"{', '.join(s['features'] or [])}{kept}")
        return 0
    if cmd == 'status':
        print(json.dumps([status(i) for i in rest], indent=1))
        return 0
    if cmd == 'verify':
        r = [verify(i) for i in rest]
        print(json.dumps(r, indent=1))
        return 0 if all(x['ok'] for x in r) else 1
    if cmd == 'remove':
        print(json.dumps([remove(i) for i in rest], indent=1))
        return 0
    if cmd == 'fetch':
        p = plan(rest)
        for s in p['models']:
            print(f"{s['title']}: {s['missing_text'] if not s['present'] else 'already on this PC'} from {s['origin']} "
                  f"({s['licence']})")
        print(f"To download: {p['download_text']} (free on the disk: {p['disk_free_text']})")
        if not p['download_bytes']:
            return 0
        if not yes:
            if input('Download now? Type yes: ').strip().lower() not in ('y', 'yes'):
                print('Nothing downloaded.')
                return 1
        try:
            r = fetch(rest, _progress)
        except FetchError as ex:
            print(f'\nNot downloaded: {ex}')
            return 2
        print(json.dumps(r))
        return 0
    print(f'unknown command {cmd!r}')
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
