"""Item-level rights, representations and receipts for keyless stock video."""
import hashlib
import html
import json
import math
import os
import re
import tempfile
import urllib.parse
from pathlib import Path

from letitedit.sound import public_stock_http as http

# See tests/t447/SOURCES.md. Search filters alone cannot establish provenance.
COLLECTIONS = {'prelinger': 'Prelinger Archives', 'universal_newsreels': 'Universal Newsreels'}
DEPOSITOR = '44887d6d76d12d639939be9457d604a3facb5d992c091f04c48d5e9144dd74c3'
ARCHIVE_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,159}')
COMMONS_ID = re.compile(r'[1-9][0-9]{0,14}')
COMMONS_API = 'https://commons.wikimedia.org/w/api.php'
# Set where nobody can add a credit to what is posted (a Studio job): only items that ask for none are offered or fetched.
CREDIT_FREE_ENV = 'LETITEDIT_STOCK_CREDIT_FREE'
SOURCES = {'archive': ('Internet Archive', 'https://archive.org/'),
           'commons': ('Wikimedia Commons', 'https://commons.wikimedia.org/')}

# A Commons licence tag is what an uploader wrote. The categories say where the file came from and what its reviewers
# still question. Offered: a contributor's own recording, and footage whose tag names a US federal agency.
COMMONS_OWN = 'self-published work'
COMMONS_AGENCY = re.compile(
    r'pd (?:nasa|usgs|usda(?: nrcs| ars)?|us (?:noaa(?: nws| glerl)?|nps|fws|blm|usda fs|epa|doe|dot|fema|hhs cdc|nih|'
    r'military|army(?: usace)?|navy|marines|air force|space force|coast guard|national guard|air national guard))')
COMMONS_OPEN_QUESTION = re.compile(
    r'review needed|review failed|review project|for license review|deletion request|copyright violation|non-free|'
    r'(?:missing|no|without an?|without) (?:permission|source|licen[cs]e)|no machine-readable|disputed|with trademark|'
    r'free depictions|derivative works')
ELSEWHERE = re.compile(r'youtube|youtu\.be|vimeo|tiktok|instagram|facebook|twitter|reddit|dailymotion|internet archive|archive\.org', re.I)
# An agency's tag on something it did not shoot: a courtesy clip, a repost, another country's satellite, a wire service.
NOT_AGENCY = re.compile(r'courtesy|reddit|rapidsave|tiktok|instagram|facebook|twitter|spacex|eumetsat|meteosat|himawari|kompsat|'
                        r'jaxa|getty|reuters|\b(?:jma|kma|esa|voa|ap|afp|nbc|cbs|cnn|abc|bbc)\b', re.I)
ADDED_SOUND = re.compile(r'\b(?:audio|music|soundtrack|song)\b', re.I)
# Work inside the recording that its uploader does not own, and footage no edit should be offered unasked.
COMMONS_SUBJECT = re.compile(
    r'\b(?:music|musical|songs?|singing|singers?|concerts?|bands?|albums?|trailers?|films?|movies?|television|tv|'
    r'performances?|chorus|choirs?|hymns?|broadcasts?|newsreels?|nightly news|nbc|cbs|cnn|bbc|cartoons?|anime|animated|video ?games?|gameplay|logos?|'
    r'advertis\w+|commercials?|porn\w*|erotic\w*|sexual\w*|nud(?:e|ity)|penis\w*|penile|vulva\w*|masturbat\w+|'
    r'ejaculat\w+|semen)\b')


class Refused(http.Unavailable):
    """A specific item cannot be offered; other hits on the same page may qualify."""


def _strings(value):
    if value is None:
        return []
    return [str(v).strip() for v in (value if isinstance(value, list) else [value]) if str(v).strip()]


def _plain(value):
    return ' '.join(html.unescape(re.sub(r'<[^>]*>', ' ', str(value or ''))).split())


def _credit_allowed(row):
    if row['attribution_required'] and os.environ.get(CREDIT_FREE_ENV) == '1':
        raise Refused('This item needs a credit, and this job takes only items that need none.')
    return row


def _records(value):
    return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []


def _positive(value):
    try:
        n = float(value)
        return n if math.isfinite(n) and n > 0 else 0
    except (TypeError, ValueError, OverflowError):
        return 0


def _cc_url(value):
    """Only known, unported CC deeds. Keep their canonical URL in the receipt."""
    match = re.fullmatch(
        r'https?://creativecommons\.org/(licenses/publicdomain|publicdomain/(?:mark|zero)/1\.0|'
        r'licenses/by(?:-sa)?/(?:1\.0|2\.0|2\.5|3\.0|4\.0))(?:/deed\.[a-zA-Z_-]+)?/?', str(value))
    if not match:
        raise Refused('The item has no supported, readable licence.')
    path = match[1]
    if path.startswith('publicdomain/zero'):
        label = 'CC0'
    elif path.startswith('licenses/by'):
        _, variant, version = path.split('/')
        label = f'CC {variant.upper()} {version}'
    else:
        label = 'Public domain'
    return label, 'https://creativecommons.org/' + path + '/'


def _archive_rights(meta):
    urls = _strings(meta.get('licenseurl'))
    if len(urls) != 1:
        raise Refused('The Archive item needs one explicit, supported licence.')
    label, url = _cc_url(urls[0])
    accepted = {label.lower(), url.lower(), urls[0].lower()}
    if label == 'Public domain':
        accepted.update({'public domain', 'creative commons public domain license'})
    for field in ('rights', 'possible-copyright-status'):
        for value in _strings(meta.get(field)):
            if _plain(value).lower().rstrip('.') not in accepted:
                raise Refused('The Archive item has additional or conflicting rights information.')
    return label, url


def _choose(files, short_side):
    usable = [f for f in files if 0 < (f.get('bytes') or f.get('estimated_bytes') or 0) <= http.MAX_VIDEO
              and f['width'] > 0 and f['height'] > 0 and f['duration_s'] > 0]
    if not usable:
        raise Refused(f'No playable version with a known size or estimate fits the {http.MAX_VIDEO // 1024**2} MiB limit.')
    def order(f):
        side = min(f['width'], f['height'])
        return (side < short_side, side if side >= short_side else -side, f.get('preference', 0))
    return min(usable, key=order)


def _archive_item(sid, short_side):
    if not ARCHIVE_ID.fullmatch(sid):
        raise Refused('Invalid Archive item identifier.')
    doc = http.get_json('archive', 'https://archive.org/metadata/' + sid)
    meta = doc.get('metadata')
    if not isinstance(meta, dict):
        raise Refused('The Archive item has no readable metadata.')
    collections = set(_strings(meta.get('collection')))
    allowed = collections.intersection(COLLECTIONS)
    depositor = hashlib.sha256(str(meta.get('uploader', '')).strip().lower().encode()).hexdigest()
    if (meta.get('identifier') != sid or meta.get('mediatype') != 'movies' or len(allowed) != 1
            or collections - COLLECTIONS.keys() - {'movies', 'moviesandfilms', 'newsandpublicaffairs'}
            or depositor != DEPOSITOR or doc.get('is_dark') or doc.get('nodownload')
            or str(meta.get('access-restricted-item', '')).lower() == 'true'):
        raise Refused('The item is outside the verified Archive film deposits.')
    collection = allowed.pop()
    label, licence_url = _archive_rights(meta)
    if label.startswith('CC BY-SA'):
        raise Refused('This Archive deposit is offered only for public domain, CC0 or CC BY.')
    creators = _strings(meta.get('creator'))
    if collection == 'universal_newsreels':
        producers = creators + _strings(meta.get('producer')) + _strings(meta.get('production-company'))
        if (label != 'Public domain' or not re.match(r'^(?:1929|19[3-5]\d|196[0-7])-\d\d-\d\d_', sid)
                or any(c.lower() not in ('universal', 'universal newsreel', 'universal newsreels') for c in producers)):
            raise Refused('The item could not be identified as a public-domain Universal newsreel.')
    # A film published with a notice from 1964 on kept its copyright without anyone renewing it.
    if collection == 'prelinger' and any(int(y) >= 1964 for f in ('date', 'year', 'title') for v in _strings(meta.get(f))
                                         for y in re.findall(r'(?<!\d)(?:19|20)\d\d(?!\d)', v)):
        raise Refused('The film is dated 1964 or later, so its public-domain mark is not enough.')
    if label.startswith('CC BY') and not creators:
        raise Refused('The required creator credit is missing.')
    files = []
    for f in _records(doc.get('files')):
        name = str(f.get('name') or '')
        fmt = str(f.get('format') or '').lower()
        if (not name.lower().endswith('.mp4') or '/' in name or '\\' in name
                or fmt not in ('h.264', 'mpeg4', '512kb mpeg4') or str(f.get('private', '')).lower() == 'true'
                or not re.fullmatch('[0-9a-f]{32}', str(f.get('md5')))):
            continue
        files.append({'url': f'https://archive.org/download/{sid}/' + urllib.parse.quote(name, safe=''),
                      'suffix': '.mp4', 'bytes': int(_positive(f.get('size'))), 'digest': ('md5', f['md5']),
                      'duration_s': _positive(f.get('length')), 'width': int(_positive(f.get('width'))),
                      'height': int(_positive(f.get('height'))), 'preference': int(fmt != 'h.264')})
    chosen = _choose(files, short_side)
    sound = str(meta.get('sound', '')).strip().lower()
    return _row('archive', sid, _plain(meta.get('title')) or sid, ', '.join(map(_plain, creators)),
                COLLECTIONS[collection], label, licence_url, 'https://archive.org/details/' + sid,
                'https://archive.org/services/img/' + sid, {'sound': True, 'silent': False}.get(sound), chosen)


def _commons_rights(meta):
    label = meta.get('LicenseShortName', '')
    machine = meta.get('License', '').lower()
    if meta.get('NonFree', '').lower() not in ('', 'false', '0', 'no'):
        raise Refused('Commons reports restricted terms for this file.')
    # These are separate from copyright and travel with the receipt. Other restrictions need human review.
    restrictions = re.split(r'\s*[,|;]\s*', meta.get('Restrictions', '').lower())
    if any(r not in ('', 'personality', 'personality rights', 'trademark', 'trademarked', 'insignia',
                     'currency', 'consent') for r in restrictions):
        raise Refused('The Commons file has additional use restrictions.')
    url = meta.get('LicenseUrl')
    if label.lower() == 'public domain' and not url:
        if machine != 'pd' or meta.get('Copyrighted', '').lower() != 'false':
            raise Refused('The Commons public-domain declaration is ambiguous.')
        name, canonical = 'Public domain', ''
    else:
        name, canonical = _cc_url(url)
    if name == 'Public domain' and meta.get('Copyrighted', '').lower() in ('true', 'yes', '1'):
        raise Refused('The Commons public-domain declaration conflicts with its copyright field.')
    codes = {'Public domain': {'pd', 'public domain'}, 'CC0': {'cc0'}}
    accepted_codes = codes.get(name, {name.lower().replace(' ', '-')})
    if label.lower() != name.lower() or (machine and machine not in accepted_codes):
        raise Refused('The Commons licence fields disagree.')
    terms = re.sub(r'[^a-z0-9.]+', ' ', meta.get('UsageTerms', '').lower()).strip()
    names = {'Public domain': {'public domain', 'public domain mark 1.0'},
             'CC0': {'cc0', 'creative commons zero public domain dedication', 'cc0 1.0 universal'}}
    if name.startswith('CC BY'):
        variant = 'attribution share alike' if name.startswith('CC BY-SA') else 'attribution'
        version = name.split()[-1]
        standard = f'creative commons {variant} {version}'
        names[name] = {standard, standard + ' international', standard + ' unported', name.lower().replace('-', ' ')}
    if terms and terms not in names[name]:
        raise Refused('The Commons usage terms do not match the stated licence.')
    return name, canonical


def _commons_origin(meta, title, label):
    categories = {c.strip().lower() for c in meta.get('Categories', '').split('|') if c.strip()}
    if any(COMMONS_OPEN_QUESTION.search(c) for c in categories):
        raise Refused('Commons reviewers have an open question about this file.')
    own = COMMONS_OWN in categories and not any(
        ELSEWHERE.search(text) for text in (*categories, meta.get('Credit', ''), meta.get('Artist', '')))
    said = ' '.join(meta.get(k, '') for k in ('Artist', 'Credit', 'Attribution'))
    agency = (label == 'Public domain' and any(COMMONS_AGENCY.fullmatch(c) for c in categories)
              and not NOT_AGENCY.search(said))
    if not own and not agency:
        raise Refused("The file is neither its uploader's own recording nor a US federal agency's.")
    if ADDED_SOUND.search(said) or any(COMMONS_SUBJECT.search(text) for text in (*categories, title.lower().replace('_', ' '))):
        raise Refused('The file may show or play work its uploader does not own.')


def _commons_item(page, short_side):
    infos = _records(page.get('videoinfo'))
    sid = str(page.get('pageid', ''))
    if not COMMONS_ID.fullmatch(sid) or page.get('ns') != 6 or not infos:
        raise Refused('The file has no current Commons video record.')
    info = infos[0]
    if not str(info.get('mime', '')).startswith('video/') and (info.get('mime'), info.get('mediatype')) != ('application/ogg', 'VIDEO'):
        raise Refused('The Commons file is not a video.')
    ext = info.get('extmetadata')
    if not isinstance(ext, dict):
        raise Refused('The Commons file has no readable licence metadata.')
    meta = {k: _plain(v.get('value')) for k, v in ext.items() if isinstance(v, dict)}
    label, licence_url = _commons_rights(meta)
    _commons_origin(meta, str(page.get('title') or ''), label)
    creator = meta.get('Artist') or meta.get('Attribution', '')
    if (label.startswith('CC BY') or meta.get('AttributionRequired', '').lower() == 'true') and not creator:
        raise Refused('The required Commons creator credit is missing.')
    page_url = 'https://commons.wikimedia.org/?curid=' + sid
    if http.allowed_url('commons', info.get('descriptionurl')):
        page_url = info['descriptionurl']
    thumb = info.get('thumburl')
    duration = _positive(info.get('duration'))
    dimensions = {'width': int(_positive(info.get('width'))), 'height': int(_positive(info.get('height')))}
    suffix = {'video/webm': '.webm', 'video/ogg': '.ogv', 'application/ogg': '.ogv', 'video/mp4': '.mp4'}.get(info.get('mime'))
    files = []
    if suffix and http.allowed_url('commons', info.get('url')):
        sha1 = str(info.get('sha1') or '')
        files.append({**dimensions, 'url': info['url'], 'suffix': suffix, 'duration_s': duration,
                      'digest': ('sha1', sha1) if re.fullmatch('[0-9a-f]{40}', sha1) else None,
                      'bytes': int(_positive(info.get('size'))), 'revision': info.get('sha1') or info.get('timestamp')})
    for d in _records(info.get('derivatives')):
        if (not str(d.get('type', '')).startswith('video/webm') or not http.allowed_url('commons', d.get('src'))
                or not urllib.parse.urlsplit(d['src']).path.lower().endswith('.webm')):
            continue
        estimate = _positive(d.get('bandwidth')) * duration / 8
        if math.isfinite(estimate):
            files.append({'url': d['src'], 'suffix': '.webm', 'width': int(_positive(d.get('width'))),
                          'height': int(_positive(d.get('height'))), 'duration_s': duration, 'bytes': None,
                          'estimated_bytes': math.ceil(estimate), 'revision': info.get('sha1') or info.get('timestamp')})
    chosen = _choose(files, short_side)
    metadata = {m.get('name'): m.get('value') for m in _records(info.get('metadata'))}
    has_sound = bool(metadata['audio']) if 'audio' in metadata else None
    return _row('commons', sid, _plain(page.get('title', '')).removeprefix('File:'), creator, 'Wikimedia Commons',
                label, licence_url or page_url, page_url, thumb if http.allowed_url('commons', thumb) else None,
                has_sound, chosen, meta.get('Attribution'), meta.get('Credit'), meta.get('Restrictions'),
                meta.get('AttributionRequired', '').lower() == 'true')


def _row(source, sid, title, creator, collection, label, licence_url, page_url, thumb, has_sound, chosen,
         attribution=None, credit=None, restrictions=None, attribution_required=False):
    credits = list(dict.fromkeys(s for s in (creator, attribution, credit, collection) if s))
    credit = ' / '.join(credits)
    line = f'{title} — {credit}. {label} ({licence_url}). Source: {page_url}.'
    attribution_required = attribution_required or label.startswith('CC BY')
    if attribution_required:
        line += ' Attribution required. Identify any changes.'
    else:
        line += ' No credit required by this declaration.'
    if label.startswith('CC BY-SA'):
        line += ' Adaptations carry the share-alike terms.'
    if restrictions:
        line += ' Source restrictions: ' + restrictions
    return {'ref': f'{source}:video:{sid}', 'kind': 'video', 'source': source, 'title': title, 'creator': creator,
            'credit': credit, 'credit_line': line, 'licence': label, 'licence_url': licence_url,
            'page_url': page_url, 'thumb': thumb, 'has_sound': has_sound, 'restrictions': restrictions,
            'attribution_required': attribution_required,
            'sound_note': ('Source marked silent.' if has_sound is False else
                           'Source sound may hold music and trigger an automatic match.' if has_sound else
                           'Sound is unverified and may hold music.'),
            'width': chosen['width'], 'height': chosen['height'], 'duration_s': chosen['duration_s'],
            'bytes': chosen['bytes'], 'estimated_bytes': chosen.get('estimated_bytes'), '_file': chosen}


def _commons_pages(params):
    data = http.get_json('commons', COMMONS_API, {
        'action': 'query', 'format': 'json', 'formatversion': 2, 'uselang': 'en', 'prop': 'videoinfo',
        'viprop': 'url|size|mime|mediatype|metadata|extmetadata|derivatives|timestamp|sha1', 'viurlwidth': 320, **params})
    query = data.get('query', {})
    if not isinstance(query, dict):
        raise http.Unavailable('Commons returned an unreadable search reply.')
    return sorted(_records(query.get('pages')), key=lambda p: _positive(p.get('index')))


def resolve(ref, short_side=1080):
    source, _, sid = ref.split(':', 2)
    if source == 'archive':
        return _archive_item(sid, short_side)
    if source != 'commons' or not COMMONS_ID.fullmatch(sid):
        raise Refused('Invalid Commons video identifier.')
    pages = _commons_pages({'pageids': sid})
    if len(pages) != 1 or str(pages[0].get('pageid')) != sid:
        raise Refused('That Commons video is no longer available.')
    return _commons_item(pages[0], short_side)


def search(source, query, page, limit):
    limit = max(1, min(40, int(limit)))
    page = max(1, int(page))
    words = re.findall(r'[^\W_]+', query, re.UNICODE)[:24]
    if not words:
        raise Refused('Enter words to search for.')
    if source == 'archive':
        scope = ' OR '.join('collection:' + key for key in COLLECTIONS)
        terms = ' AND '.join('"' + w + '"' for w in words)
        data = http.get_json(source, 'https://archive.org/advancedsearch.php', {
            'q': f'({scope}) AND mediatype:movies AND licenseurl:* AND ({terms})',
            'rows': limit, 'page': page, 'fl[]': 'identifier', 'output': 'json'})
        response = data.get('response')
        if not isinstance(response, dict) or not isinstance(response.get('docs'), list):
            raise http.Unavailable('Archive returned an unreadable search reply.')
        hits = _records(response['docs'])
    else:
        hits = _commons_pages({'generator': 'search', 'gsrsearch': ' '.join(words) + ' filetype:video',
                              'gsrnamespace': 6, 'gsroffset': (page - 1) * limit, 'gsrlimit': limit})
    results = []
    silent = 0
    for hit in hits[:limit]:
        try:
            row = (_archive_item(str(hit.get('identifier', '')), 1080) if source == 'archive'
                   else _commons_item(hit, 1080))
            results.append(_credit_allowed(row))
        except Refused:
            continue
        except http.Unavailable:                # one item's record: the others may still answer, but a down source is left alone
            silent += 1
            if silent > 1:
                if not results:
                    raise
                break
    return results


def public_fields(row):
    return {k: v for k, v in row.items() if k != '_file'}


def store(ref, home, short_side=1080, preview=False):
    row = _credit_allowed(resolve(ref, short_side))
    chosen = row['_file']
    source = row['source']
    # Content and credit can both change upstream. Existing project receipts remain reproducible.
    identity = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()[:24]
    stem = f'stock-{source}-{identity}'
    if preview:
        if not row['thumb']:
            raise Refused('The item has no preview picture.')
        target = home / 'previews' / (stem + '.jpg')
        if not target.is_file():
            http.download(source, row['thumb'], target, None, http.MAX_PREVIEW)
        return str(target)
    target = home / 'stock' / (stem + chosen['suffix'])
    car = target.with_suffix('.json')
    receipt = {**public_fields(row), 'kind': 'stock', 'media': 'video', 'file_url': chosen['url']}
    if target.is_file() and car.is_file():
        try:
            cached = json.loads(car.read_text(encoding='utf-8-sig'))
            size = target.stat().st_size
            if size > 0 and cached == {**receipt, 'bytes': size} and chosen['bytes'] in (None, size):
                return {**cached, 'path': str(target), 'already_on_this_pc': True}
        except (OSError, ValueError):
            pass
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as staging:
        staged = Path(staging) / target.name
        got = http.download(source, chosen['url'], staged, chosen['bytes'], http.MAX_VIDEO, chosen.get('digest'))
        receipt['bytes'] = got
        staged_receipt = staged.with_suffix('.json')
        staged_receipt.write_text(json.dumps(receipt, ensure_ascii=False), encoding='utf-8')
        # A visible clip always has its licence beside it, including after an interrupted fetch.
        os.replace(staged_receipt, car)
        os.replace(staged, target)
    return {**receipt, 'path': str(target), 'downloaded_bytes': got}
