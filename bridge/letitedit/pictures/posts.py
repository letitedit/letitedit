"""Pictures of public posts (a post on X or Reddit, a news article), drawn from the platform's own public data and saved
into the video's pictures folder with a record, like a real picture (real_pictures.py), so exports and reviews list
them.

How each is drawn, in a headless Edge or Chrome on a new, empty profile (the browser motion clips draw with), by
motion\\runtime\\post-capture.js, which crops the picture to the post and measures every word of its text:
    x        the post as X's own embed draws it (X's public oEmbed, publish.x.com: no key, no sign-in)
    reddit   a plain card (no platform logo) of the post's title, community and author as Reddit's public oEmbed gives
             them (Reddit refuses automated browsers its own embed, so its embed is not drawn)
    article  a plain card of the page's own title, site, author, date, summary and picture, from its meta tags
No word is typed, reworded or shortened here: the words are the platform's or the page's own.

The parts, for the AI to use as it likes:
    theme       light | dark (the platform's own two looks)
    hide        parts left out: buttons (the like, reply and copy-link row under the date; the card's edge is drawn
                again under the date), avatar, date
    words/lines every word's and every line's box, as fractions of the picture, and the post's text
    highlight   words of the post marked on the picture: style marker (a colour under the text), underline or box,
                in any colour
    variants    more pictures of the same post, each with other words marked: 'lines' (one per line), 'words' (one
                per word) or a list of phrases, to swap while the person talks about each part

What it never does: sign in, use a person's own browser profile or sign-ins, use a paid API, or draw a post the embed
service doesn't give (deleted, protected or private posts): those are skipped with the reason.

    python posts.py capture <post or article url> <project.mlt> [light|dark]
"""
from __future__ import annotations
import letitedit.core.quiet_subprocess as quiet_subprocess  # noqa: F401  (no console windows)

import hashlib
import html as html_mod
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
from pathlib import Path

import letitedit.pictures.real_pictures as real_pictures

from letitedit.core import paths as _paths
SCRIPT = _paths.CODE_ROOT / 'motion' / 'runtime' / 'post-capture.js'
THEMES = ('light', 'dark')
PARTS = ('buttons', 'avatar', 'date')
STYLES = ('marker', 'underline', 'box')
SCALE = 2                     # device pixels per CSS pixel: a 550 px card is 1100 px wide
VIEW_W = 600
TIMEOUT_S = 40
CARD_RADIUS = 12              # CSS px, X's embed card
MAX_VARIANTS = 60
COLOURS = {'light': (255, 222, 70), 'dark': (29, 155, 240)}

_X_HOSTS = ('x.com', 'twitter.com', 'mobile.twitter.com', 'mobile.x.com', 'www.x.com', 'www.twitter.com')
_X_STATUS = re.compile(r'^/(?P<user>[A-Za-z0-9_]{1,15})/status(?:es)?/(?P<id>[0-9]{1,25})(?:/(?:photo|video)/[0-9]+)?/?')
X_OEMBED = 'https://publish.x.com/oembed'
_REDDIT_HOSTS = ('reddit.com', 'www.reddit.com', 'old.reddit.com', 'new.reddit.com', 'np.reddit.com', 'm.reddit.com')
_REDDIT_POST = re.compile(r'^/r/(?P<sub>[A-Za-z0-9_]{2,21})/comments/(?P<id>[a-z0-9]{1,12})(?:/(?P<slug>[^/?#]+))?/?')
REDDIT_OEMBED = 'https://www.reddit.com/oembed'
X_FIND = {'text': '[data-testid="tweetText"]', 'date': 'time', 'avatar': '[data-testid^="UserAvatar-Container"]',
          'more': '[data-testid="tweet-text-show-more-link"]'}
CARD_FIND = {'text': '[data-part="text"]', 'date': '[data-part="date"]', 'avatar': '[data-part="avatar"]',
             'name': '[data-part="name"]', 'handle': '[data-part="handle"]'}


class Skipped(Exception):
    """The post can't be drawn; the message says why in plain words."""


# ---------------------------------------------------------------- links

def parse(url):
    """{platform, url (clean), id, user} for a post link; raises Skipped for a link this can't draw."""
    u = str(url or '').strip()
    if not re.match(r'^https?://', u, re.I):
        raise Skipped(f'not a web address: {u or "(empty)"}')
    p = urllib.parse.urlparse(u)
    host = (p.hostname or '').lower()
    if host in _X_HOSTS:
        m = _X_STATUS.fullmatch(p.path)
        if not m:
            raise Skipped(f'{u} is an X address but not a post (a post\'s address has /status/ and a number)')
        return {'platform': 'x', 'id': m.group('id'), 'user': m.group('user'),
                'url': f'https://x.com/{m.group("user")}/status/{m.group("id")}'}
    if host in _REDDIT_HOSTS or host.endswith('.reddit.com') or host == 'redd.it':
        m = _REDDIT_POST.fullmatch(p.path)
        if not m:
            raise Skipped(f'{u} is a Reddit address but not a post\'s own (a post\'s address has /r/<community>/comments/; '
                          'a share link or short link: open it and use the address it lands on)')
        slug = f'{m.group("slug")}/' if m.group('slug') else ''
        return {'platform': 'reddit', 'id': m.group('id'), 'user': m.group('sub'),
                'url': f'https://www.reddit.com/r/{m.group("sub")}/comments/{m.group("id")}/{slug}'}
    return {'platform': 'article', 'id': hashlib.sha1(u.encode('utf-8')).hexdigest()[:10], 'user': host, 'url': u}


# ---------------------------------------------------------------- the embed

def _plain(fragment):
    """Text of an embed's HTML fragment: line breaks kept, tags dropped, entities read."""
    t = re.sub(r'<br\s*/?>', '\n', fragment or '', flags=re.I)
    t = re.sub(r'<[^>]+>', '', t)
    return html_mod.unescape(t).strip()


def x_embed(post, theme='light'):
    """X's public oEmbed answer for a post: {html, author_name, author_url, url, text, date}. Skipped when X's embed
    service doesn't give the post (deleted, protected, suspended or not public)."""
    q = urllib.parse.urlencode({'url': post['url'], 'dnt': 'true', 'omit_script': '1', 'theme': theme})
    try:
        meta = real_pictures._json(f'{X_OEMBED}?{q}')
    except urllib.error.HTTPError as e:
        if e.code in (403, 404):
            raise Skipped(f'X does not show this post to the public (deleted, protected or private): {post["url"]}') from e
        raise Skipped(f'X\'s embed service answered {e.code} for {post["url"]}') from e
    if not isinstance(meta, dict) or 'twitter-tweet' not in str(meta.get('html') or ''):
        raise Skipped(f'X\'s embed service gave no post for {post["url"]}')
    body = re.search(r'<p[^>]*>(.*?)</p>', meta['html'], re.S)
    date = re.findall(r'<a [^>]*>([^<]*)</a>\s*</blockquote>', meta['html'])
    return {'html': meta['html'], 'author_name': meta.get('author_name'), 'author_url': meta.get('author_url'),
            'url': meta.get('url') or post['url'], 'text': _plain(body.group(1)) if body else '',
            'date': date[-1].strip() if date else None}


def page_html(embed_html, theme):
    """A page holding only the post's embed code, with X's own embed script."""
    quote = re.sub(r'<script[^>]*>.*?</script>', '', embed_html, flags=re.S | re.I)
    quote = quote.replace('<blockquote class="twitter-tweet"',
                          f'<blockquote class="twitter-tweet" data-theme="{theme}" data-conversation="none"', 1)
    return ('<!doctype html><html><head><meta charset="utf-8"><style>html,body{margin:0;padding:8px;'
            'background:transparent}.twitter-tweet{margin:0!important}</style></head><body>' + quote +
            '<script async src="https://platform.x.com/widgets.js" charset="utf-8"></script></body></html>')


def _date(value):
    """'2026-07-09T08:03:00Z' -> 'July 9, 2026'; anything else as it is."""
    import datetime
    v = str(value or '').strip()
    try:
        d = datetime.datetime.fromisoformat(v.replace('Z', '+00:00'))
        return f'{d:%B} {d.day}, {d.year}'
    except ValueError:
        return v or None


def reddit_post(post):
    """Reddit's public oEmbed answer for a post: {title, author, community}. Skipped when Reddit doesn't give it."""
    q = urllib.parse.urlencode({'url': post['url']})
    try:
        meta = real_pictures._json(f'{REDDIT_OEMBED}?{q}')
    except urllib.error.HTTPError as e:
        if e.code in (403, 404):
            raise Skipped(f'Reddit does not show this post to the public (deleted, removed or private): {post["url"]}') from e
        raise Skipped(f'Reddit\'s embed service answered {e.code} for {post["url"]}') from e
    if not isinstance(meta, dict) or not meta.get('title'):
        raise Skipped(f'Reddit\'s embed service gave no post for {post["url"]}')
    sub = re.search(r'reddit\.com/r/([A-Za-z0-9_]{2,21})/?"', str(meta.get('html') or ''))
    return {'title': html_mod.unescape(str(meta['title'])), 'author': meta.get('author_name'),
            'community': sub.group(1) if sub else post['user']}


_META = re.compile(r'<meta\s+[^>]*>', re.I)
_ATTR = re.compile(r'([a-zA-Z:_-]+)\s*=\s*("[^"]*"|\'[^\']*\')')


def _metas(page):
    out = {}
    for tag in _META.findall(page):
        attrs = {k.lower(): html_mod.unescape(v[1:-1]) for k, v in _ATTR.findall(tag)}
        key = (attrs.get('property') or attrs.get('name') or '').lower()
        if key and 'content' in attrs and key not in out:
            out[key] = attrs['content'].strip()
    return out


def _ld(page):
    """The first schema.org article in a page's JSON-LD: {headline, datePublished, author}."""
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S | re.I):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        items = data if isinstance(data, list) else data.get('@graph', [data]) if isinstance(data, dict) else []
        for it in items:
            if isinstance(it, dict) and 'Article' in str(it.get('@type', '')):
                return it
    return {}


def article(post):
    """An article page's own title, site, author, date, summary and picture, from its meta tags and JSON-LD.
    Skipped when the site refuses the page or it names no title."""
    try:
        data, final, ctype = real_pictures._http(post['url'], max_bytes=real_pictures.MAX_PAGE_BYTES,
                                                 accept='text/html,application/xhtml+xml')
    except urllib.error.HTTPError as e:
        raise Skipped(f'the site would not give its page ({e.code}): {post["url"]}') from e
    except real_pictures.NotAPicture as e:
        raise Skipped(f'the page is too big to read: {post["url"]}') from e
    if 'html' not in ctype:
        raise Skipped(f'{post["url"]} is not a web page ({ctype or "unknown type"})')
    # the page's own character set (its <meta charset>, or the http-equiv form), else UTF-8
    head = data[:4096].decode('ascii', errors='replace')
    charset = re.search(r'<meta[^>]+charset\s*=\s*["\']?([\w-]+)', head, re.I)
    try:
        page = data.decode(charset.group(1) if charset else 'utf-8', errors='replace')
    except LookupError:
        page = data.decode('utf-8', errors='replace')
    meta, ld = _metas(page), _ld(page)
    title = meta.get('og:title') or meta.get('twitter:title') or ld.get('headline')
    if not title:
        m = re.search(r'<title[^>]*>(.*?)</title>', page, re.S | re.I)
        title = html_mod.unescape(m.group(1)).strip() if m else None
    if not title:
        raise Skipped(f'the page names no title to show: {post["url"]}')
    author = ld.get('author')
    if isinstance(author, list):
        author = author[0] if author else None
    if isinstance(author, dict):
        author = author.get('name')
    if not author and meta.get('author') and not str(meta['author']).startswith('http'):
        author = meta['author']
    host = urllib.parse.urlparse(final).hostname or post['user']
    image = meta.get('og:image') or meta.get('twitter:image')
    return {'title': ' '.join(str(title).split()), 'site': meta.get('og:site_name') or host.removeprefix('www.'),
            'author': ' '.join(str(author).split()) if author else None,
            'date': _date(meta.get('article:published_time') or ld.get('datePublished') or meta.get('date')),
            'summary': ' '.join((meta.get('og:description') or meta.get('description') or '').split()) or None,
            'image': urllib.parse.urljoin(final, image) if image else None,
            'url': urllib.parse.urljoin(final, meta.get('og:url') or '')}


def _image_uri(url):
    """A data: address for a page's own picture, or None when it can't be had."""
    import base64
    if not url:
        return None
    try:
        data, _final, _ = real_pictures._http(url, accept='image/*')
        kind, _w, _h, data, _ext = real_pictures.check_picture(data)
    except Exception:  # noqa: BLE001 - a card without its picture is still the article
        return None
    return f'data:image/{"jpeg" if kind == "jpeg" else "png"};base64,' + base64.b64encode(data).decode('ascii')


CARD_CSS = {
    'light': {'bg': '#ffffff', 'fg': '#0f1419', 'dim': '#536471', 'rim': '#cfd9de'},
    'dark': {'bg': '#15202b', 'fg': '#f7f9f9', 'dim': '#8b98a5', 'rim': '#425364'}}


def card_html(theme, name, handle=None, label=None, title=None, summary=None, date=None, picture=None):
    """A plain card (no platform logo) holding a post's or an article's own words, for the browser to draw."""
    c = CARD_CSS[theme]
    e = html_mod.escape
    pic = f'<img data-part="avatar" class="pic" src="{picture}">' if picture else ''
    who = f'<span class="dot"> · </span><span data-part="handle" class="dim">{e(handle)}</span>' if handle else ''
    lab = f'<span class="label dim">{e(label)}</span>' if label else ''
    body = (f'<div class="title">{e(title)}</div>' if title else '') + (f'<div class="sum">{e(summary)}</div>' if summary else '')
    when = f'<div data-part="date" class="date dim">{e(date)}</div>' if date else ''
    return ('<!doctype html><html><head><meta charset="utf-8"><style>'
            'html,body{margin:0;padding:8px;background:transparent}'
            f'#card{{width:550px;box-sizing:border-box;background:{c["bg"]};color:{c["fg"]};border:1px solid {c["rim"]};'
            'border-radius:12px;overflow:hidden;overflow-wrap:anywhere;font-family:"Segoe UI",system-ui,-apple-system,Roboto,Arial,sans-serif}'
            '.pic{display:block;width:100%;max-height:290px;object-fit:cover}'
            '.in{padding:14px 16px 12px}.head{display:flex;align-items:baseline;font-size:15px;line-height:20px}'
            '.name{font-weight:700}.label{margin-left:auto;font-size:13px}'
            f'.dim{{color:{c["dim"]}}}.dot{{color:{c["dim"]};white-space:pre}}'
            '.title{font-size:22px;line-height:28px;font-weight:700;margin-top:8px}'
            '.sum{font-size:16px;line-height:22px;margin-top:6px}.date{font-size:14px;margin-top:10px}'
            '</style></head><body><div id="card">' + pic + '<div class="in"><div class="head">'
            f'<span data-part="name" class="name">{e(name)}</span>{who}{lab}</div>'
            f'<div data-part="text">{body}</div>{when}</div></div></body></html>')


def source(post, theme):
    """What to draw and what to record for a parsed link: {page, in_frame, selector, find, record fields}."""
    if post['platform'] == 'x':
        embed = x_embed(post, theme)
        return {'page': page_html(embed['html'], theme), 'in_frame': True, 'selector': 'iframe[id^="twitter-widget"]',
                'find': X_FIND, 'platform_name': 'X', 'source_page': embed['url'].split('?')[0],
                'title': f'Post by {embed["author_name"]}', 'author': embed['author_name'],
                'handle': (urllib.parse.urlparse(embed['author_url'] or '').path.strip('/').split('/') or [''])[-1]
                or post['user'],
                'author_url': embed['author_url'], 'posted': embed['date'], 'text': embed['text'],
                'drawn_by': "the platform's public embed (X oEmbed, publish.x.com), no key and no sign-in",
                'slug': f'post-{post["user"]}-{post["id"]}'}
    if post['platform'] == 'reddit':
        r = reddit_post(post)
        return {'page': card_html(theme, f'r/{r["community"]}', f'u/{r["author"]}' if r['author'] else None, 'Reddit',
                                  r['title']),
                'in_frame': False, 'selector': '#card', 'find': CARD_FIND, 'platform_name': 'Reddit',
                'source_page': post['url'], 'title': f'Reddit post: {r["title"]}', 'author': r['author'],
                'community': r['community'], 'text': r['title'],
                'drawn_by': "a plain letitedit card of the post's title, community and author from Reddit's public "
                            'oEmbed (reddit.com/oembed), no key and no sign-in',
                'slug': f'reddit-{r["community"]}-{post["id"]}'}
    a = article(post)
    picture = _image_uri(a['image'])
    return {'page': card_html(theme, a['site'], a['author'], None, a['title'], a['summary'], a['date'],
                              picture),
            'picture_note': 'The article picture was unavailable' if a['image'] and not picture else None,
            'in_frame': False, 'selector': '#card', 'find': CARD_FIND, 'platform_name': a['site'],
            'source_page': a['url'], 'title': f'Article: {a["title"]}', 'author': a['author'], 'site': a['site'],
            'posted': a['date'], 'text': '\n\n'.join(t for t in (a['title'], a['summary']) if t),
            'drawn_by': "a plain letitedit card of the page's own title, site, author, date, summary and picture "
                        '(its meta tags), no sign-in', 'slug': f'article-{a["title"][:30]}', 'kind': 'article'}


# ---------------------------------------------------------------- drawing

def _draw(page, out, hide, src):
    """Run post-capture.js on a page; its answer {ok, width, height, trimmed, hidden, words, parts, frame_text}."""
    import letitedit.pictures.motion as motion
    job = Path(page).with_suffix('.json')
    job.write_text(json.dumps({'page': str(page), 'out': str(out), 'width': VIEW_W, 'scale': SCALE,
                               'selector': src['selector'], 'in_frame': src['in_frame'], 'find': src['find'],
                               'has_buttons': src['in_frame'],
                               'timeout_s': TIMEOUT_S, 'hide': list(hide)}), encoding='utf-8')
    try:
        r = subprocess.run([motion.node_exe(), str(SCRIPT), motion.browser_exe(), str(job)], capture_output=True,
                           text=True, encoding='utf-8', errors='replace', timeout=TIMEOUT_S + 40,
                           env=motion.clean_env(), creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired as e:
        raise Skipped('the browser did not finish drawing the post in time') from e
    lines = [ln for ln in (r.stdout or '').splitlines() if ln.strip().startswith('{')]
    if not lines:
        raise RuntimeError('the post drawing step gave no answer: ' + (r.stderr or '').strip()[-400:])
    ans = json.loads(lines[-1])
    if not ans.get('ok'):
        raise Skipped(ans.get('error') or 'the post did not draw')
    return ans


def _norm(word):
    """A word as matching sees it: any script's letters and digits (and @, #), case folded, punctuation dropped."""
    import unicodedata
    return re.sub(r'[^\w@#]+', '', unicodedata.normalize('NFKC', str(word)).casefold()).replace('_', '')


def layout(words, width, height):
    """Word boxes from the browser (CSS px from the picture's top left) as {words: [{w, line, box}], lines: [{text,
    box}]}, boxes as fractions [x0, y0, x1, y1] of the picture (width x height CSS px)."""
    out, lines = [], []
    for w, x0, y0, x1, y1 in words:
        if lines and abs(y0 - lines[-1]['_top']) < (y1 - y0) * 0.5:
            line = lines[-1]
        else:
            line = {'_top': y0, '_words': []}
            lines.append(line)
        line['_words'].append(len(out))
        out.append({'w': w, 'line': len(lines) - 1, '_px': (x0, y0, x1, y1)})

    def frac(b):
        return [round(b[0] / width, 4), round(b[1] / height, 4), round(b[2] / width, 4), round(b[3] / height, 4)]

    for w in out:
        w['box'] = frac(w['_px'])
    rows = []
    for line in lines:
        px = [out[i]['_px'] for i in line['_words']]
        rows.append({'text': ' '.join(out[i]['w'] for i in line['_words']),
                     'box': frac((min(b[0] for b in px), min(b[1] for b in px), max(b[2] for b in px), max(b[3] for b in px)))})
    return {'words': out, 'lines': rows}


def find(words, phrase):
    """The word indexes [i, j) where `phrase` is in the post, or None. Case, punctuation and spacing are ignored."""
    want = [t for t in (_norm(x) for x in str(phrase).split()) if t]
    have = [(i, t) for i, t in enumerate(_norm(w['w']) for w in words) if t]   # a lone ':' or '--' is not a word
    toks = [t for _, t in have]
    if not want:
        return None
    for k in range(len(toks) - len(want) + 1):
        if toks[k:k + len(want)] == want:
            return have[k][0], have[k + len(want) - 1][0] + 1
    return None


def marks_for(words, span):
    """One box per line (picture fractions) over the words [i, j)."""
    boxes = {}
    for w in words[span[0]:span[1]]:
        b = boxes.setdefault(w['line'], list(w['box']))
        b[0], b[1], b[2], b[3] = min(b[0], w['box'][0]), min(b[1], w['box'][1]), max(b[2], w['box'][2]), max(b[3], w['box'][3])
    return [boxes[k] for k in sorted(boxes)]


def _colour(value, theme):
    if value in (None, ''):
        return COLOURS[theme]
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        return tuple(int(v) for v in value[:3])
    m = re.fullmatch(r'#?([0-9a-fA-F]{6})', str(value).strip())
    if m:
        h = m.group(1)
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    from PIL import ImageColor
    try:
        return ImageColor.getrgb(str(value))[:3]
    except ValueError:
        raise ValueError(f'highlight colour: a colour name, #rrggbb or [r, g, b], not {value!r}') from None


def edge(im, trimmed):
    """The card's edge drawn again (rounded corners and its 1 px border, the border's colour read from the card's own
    top edge) when the bottom was trimmed."""
    import numpy as np
    from PIL import Image, ImageDraw
    if not trimmed:
        return im
    w, h = im.size
    r, k = CARD_RADIUS * SCALE, 4
    x = w // 2
    rim = next((im.getpixel((x, y)) for y in range(0, 6) if im.getpixel((x, y))[3] > 200), (207, 217, 222, 255))
    mask = Image.new('L', (w * k, h * k), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=r * k, fill=255)
    mask = mask.resize((w, h), Image.LANCZOS)
    im.putalpha(Image.fromarray(np.minimum(np.array(im.getchannel('A')), np.array(mask))))
    border = Image.new('RGBA', (w * k, h * k), (0, 0, 0, 0))
    ImageDraw.Draw(border).rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=r * k,
                                             outline=tuple(rim[:3]) + (255,), width=SCALE * k)
    im.alpha_composite(border.resize((w, h), Image.LANCZOS))
    return im


def mark(im, boxes, theme, style='marker', colour=None):
    """A copy of the card with these boxes (picture fractions) marked: a colour under the text (multiplied on a light
    card, screened on a dark one, so the text itself is unchanged), an underline or a box."""
    from PIL import Image, ImageChops, ImageDraw
    if style not in STYLES:
        raise ValueError(f'highlight style is one of {", ".join(STYLES)}')
    rgb = _colour(colour, theme)
    out = im.copy()
    w, h = out.size
    pad = 3 * SCALE
    for f in boxes or []:
        x0, y0, x1, y1 = f[0] * w - pad, f[1] * h, f[2] * w + pad, f[3] * h
        if style == 'marker':
            box = [max(0, int(x0)), max(0, int(y0 + SCALE)), min(w, int(x1)), min(h, int(y1 - SCALE))]
            if box[2] <= box[0] or box[3] <= box[1]:
                continue
            region = out.crop(box)
            tint = Image.new('RGBA', region.size, rgb + (255,))
            if theme == 'light':
                mixed = ImageChops.multiply(region, tint)
            else:   # a dark card: the colour shows through the dark ground, the light text stays light
                mixed = ImageChops.screen(region, Image.new('RGBA', region.size, tuple(c * 3 // 5 for c in rgb) + (255,)))
            mixed.putalpha(region.getchannel('A'))
            out.paste(mixed, box[:2])
        elif style == 'underline':
            t = max(2, round(2.5 * SCALE))
            ImageDraw.Draw(out).rectangle([x0 + pad, y1 - t, x1 - pad, y1], fill=rgb + (255,))
        else:
            ImageDraw.Draw(out).rounded_rectangle([x0, y0 - SCALE, x1, y1 + SCALE], radius=4 * SCALE,
                                                  outline=rgb + (255,), width=max(2, round(1.5 * SCALE)))
    return out


# ---------------------------------------------------------------- the record

def credit_line(rec):
    """One line for a description or a review: whose post or article, where, when, its address."""
    when = f', {rec["posted"]}' if rec.get('posted') else ''
    if rec.get('kind') == 'article':
        by = f' by {rec["author"]}' if rec.get('author') else ''
        return f'{rec.get("title")}, {rec.get("site")}{by}{when} ({rec.get("source_page")})'
    if rec.get('source') == 'reddit':
        by = f'u/{rec["author"]} ' if rec.get('author') else ''
        return f'Post by {by}in r/{rec.get("community")} on Reddit ({rec.get("source_page")})'
    who = rec.get('author') or ''
    handle = f' (@{rec["handle"]})' if rec.get('handle') else ''
    return f'Post by {who}{handle} on {rec.get("platform_name", "the web")}{when} ({rec.get("source_page")})'


def _phrases(highlight):
    if highlight in (None, '', []):
        return []
    return [highlight] if isinstance(highlight, str) else [str(p) for p in highlight]


def _variants(variants, words, lines):
    """[(phrase, span or None)]: 'lines' and 'words' by their own places in the post (a repeated word marks its own
    place, a word that is only punctuation is passed over), phrases by where they are first said."""
    if variants in (None, '', []):
        return []
    if variants == 'lines':
        out = []
        for n, row in enumerate(lines):
            idx = [i for i, w in enumerate(words) if w['line'] == n and _norm(w['w'])]
            if idx:
                out.append((row['text'], (idx[0], idx[-1] + 1)))
        return out
    if variants == 'words':
        return [(w['w'], (i, i + 1)) for i, w in enumerate(words) if _norm(w['w'])]
    phrases = [variants] if isinstance(variants, str) else [str(v) for v in variants]
    return [(ph, find(words, ph)) for ph in phrases]


def _save(side, slug, im, base, extra):
    import io
    buf = io.BytesIO()
    im.save(buf, 'PNG')
    data = buf.getvalue()
    path = real_pictures._reserve(side, slug, '.png')
    path.write_bytes(data)
    rec = dict(base, **extra)
    rec.update({'id': path.stem, 'file': path.name, 'width': im.width, 'height': im.height, 'bytes': len(data),
                'sha256': hashlib.sha256(data).hexdigest()})
    rec = {k: v for k, v in rec.items() if v not in (None, '', [])}
    rec['credit_line'] = credit_line(rec)
    car = path.with_suffix('.json')
    car.write_text(json.dumps(rec, indent=1, ensure_ascii=False), encoding='utf-8')
    with open(side / 'pictures.jsonl', 'a', encoding='utf-8') as f:
        f.write(json.dumps({'id': rec['id'], 'file': path.name, 'title': rec['title'], 'kind': rec['kind'],
                            'licence': rec['licence'], 'source_page': rec['source_page'],
                            'fetched_at': rec['fetched_at']}, ensure_ascii=False) + '\n')
    return path, car, rec


def capture(url, project=None, folder=None, theme='light', hide=('buttons',), highlight=None, style='marker',
            colour=None, variants=None, name=None):
    """Draw one public post and save it into the video's pictures folder with its record (words and lines with their
    boxes, the post's text). Returns {path, record_path, record, variants: [{phrase, path}]}; {skipped: True, reason}
    when it can't be drawn; {offline: True, note} offline."""
    if theme not in THEMES:
        raise ValueError(f'theme is one of {", ".join(THEMES)}')
    hide = [hide] if isinstance(hide, str) else list(hide or [])
    bad = [p for p in hide if p not in PARTS]
    if bad:
        raise ValueError(f'hide takes {", ".join(PARTS)}, not {", ".join(bad)}')
    if style not in STYLES:
        raise ValueError(f'highlight style is one of {", ".join(STYLES)}')
    _colour(colour, theme)
    side = real_pictures.side_folder(project and str(Path(project).resolve()), folder and str(Path(folder).resolve()))
    try:
        post = parse(url)
        src = source(post, theme)
    except real_pictures.Offline as e:
        return {'offline': True, 'note': real_pictures.OFFLINE_NOTE, 'detail': str(e)}
    except Skipped as e:
        return {'skipped': True, 'url': str(url), 'reason': str(e)}
    work = Path(tempfile.mkdtemp(prefix='letitedit-post-'))
    try:
        page = work / 'post.html'
        page.write_text(src['page'], encoding='utf-8')
        shot = work / 'post.png'
        try:
            ans = _draw(page, shot, hide, src)
        except Skipped as e:
            return {'skipped': True, 'url': post['url'], 'reason': str(e)}
        from PIL import Image
        with Image.open(shot) as raw:
            # Chrome can clip a tall card at the viewport. Its layout boxes would then
            # describe words outside the PNG. Allow one CSS pixel for fractional bounds.
            if any(abs(actual - ans[key] * SCALE) > SCALE for actual, key in zip(raw.size, ('width', 'height'))):
                return {'skipped': True, 'url': post['url'], 'reason': 'the browser cropped part of the post'}
            card = edge(raw.convert('RGBA'), ans.get('trimmed'))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    boxes = ans.get('words') or []
    if any(x0 < -1 or y0 < -1 or x1 > ans['width'] + 1 or y1 > ans['height'] + 1
           for _, x0, y0, x1, y1 in boxes):
        return {'skipped': True, 'url': post['url'], 'reason': 'the post text extends outside the picture'}
    lay = layout(boxes, ans['width'], ans['height'])
    words = lay['words']
    marks, missing = [], []
    for p in _phrases(highlight):
        span = find(words, p)
        if span is None:
            missing.append(p)
        else:
            marks += marks_for(words, span)
    if missing:
        return {'skipped': True, 'url': post['url'],
                'reason': 'these words are not in the post, so nothing is marked: ' + '; '.join(missing)}
    spans = _variants(variants, words, lay['lines'])[:MAX_VARIANTS]
    absent = [p for p, s in spans if s is None]
    if absent:
        return {'skipped': True, 'url': post['url'],
                'reason': 'these variant words are not in the post: ' + '; '.join(absent)}
    base = {k: v for k, v in src.items() if k not in ('page', 'in_frame', 'selector', 'find', 'slug')}
    base.update({'kind': src.get('kind', 'post'), 'source': post['platform'], 'asked_url': str(url), 'theme': theme,
                 'hidden': ans.get('hidden') or [], 'format': 'png', 'frame_text': ans.get('frame_text'),
                 'licence': f'not stated: the {"article" if post["platform"] == "article" else "post"} belongs to its author',
                 'fetched_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'by': real_pictures.USER_AGENT})
    slug = real_pictures._slug(name or src['slug'])
    shown = [{'w': w['w'], 'line': w['line'], 'box': w['box']} for w in words]
    parts = {k: [round(b[0] / ans['width'], 4), round(b[1] / ans['height'], 4), round(b[2] / ans['width'], 4),
                 round(b[3] / ans['height'], 4)] for k, b in (ans.get('parts') or {}).items() if b}
    main = mark(card, marks, theme, style, colour) if marks else card
    path, car, rec = _save(side, slug, main, base, {
        'highlight': _phrases(highlight), 'highlight_style': style if marks else None,
        'words': shown, 'lines': lay['lines'], 'parts': parts})
    out = {'path': str(path), 'record_path': str(car), 'record': rec, 'variants': []}
    for i, (p, span) in enumerate(spans, 1):
        vpath, _vcar, _ = _save(side, f'{slug}-v{i}', mark(card, marks_for(words, span), theme, style, colour), base,
                                {'variant_of': path.name, 'highlight': [p], 'highlight_style': style,
                                 'words': shown, 'lines': lay['lines'], 'parts': parts})
        out['variants'].append({'phrase': p, 'path': str(vpath)})
    return out


if __name__ == '__main__':
    if len(sys.argv) >= 4 and sys.argv[1] == 'capture':
        print(json.dumps(capture(sys.argv[2], project=sys.argv[3], theme=sys.argv[4] if len(sys.argv) > 4 else 'light'),
                         indent=1, ensure_ascii=False))
    else:
        print(__doc__)
