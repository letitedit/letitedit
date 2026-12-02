"""Fonts for text that FFmpeg draws (libass for .ass layers and the ass and subtitles filters; drawtext): the bundled
library, Google Fonts families (fetched when named) and this PC's own fonts, by the family and weight asked for.

    document(script, fetch=True)    what an .ass script needs: .folder (the renderer's fontsdir, or None), .notes
                                    (plain words for a font that isn't there), .key (for a render's cache name)
    graph(text, base=None, fetch=True)
                                    a filter chain or graph with its drawtext, ass and subtitles filters pointed at those
                                    fonts: (text, notes, key). Unchanged when it asks for nothing letitedit has to hand over
    option(path)                    a file or folder path as a filter option value
    pattern(value)                  drawtext's font= ('Montserrat:style=Bold') as (family, weight, italic)

libass reads only the files directly in one folder and finds a face by its first family name; it, like drawtext, draws
a variable font's default instance (Montserrat's is Thin). So each face asked for is made from the font's file, once per
PC (<cache>\\text-fonts): at the weight asked, under the name asked, and handed over in a folder that holds only those.
A weight a family doesn't have draws as its nearest one, never an imitated bold. A name that can't be had draws in Inter
and the notes say so. Fonts the PC installed for everyone are left for the renderer to find.
"""
from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

from letitedit.catalogs import fonts, google_fonts
from letitedit.core import host

STAND_IN = 'Inter'
RETRY_S = 60                     # before a Google Fonts family that couldn't be fetched is tried again
_FAILED = {}
_VERSION = 1                     # of the made faces
_GENERIC = {'sans-serif', 'sans', 'serif', 'monospace', 'mono', 'cursive', 'fantasy', 'system-ui'}
_FONT_EXT = ('.ttf', '.otf', '.ttc')
_SUBTITLES = ('.ass', '.ssa', '.srt', '.vtt')
_STYLE_COLUMNS = ['name', 'fontname', 'fontsize', 'primarycolour', 'secondarycolour', 'outlinecolour', 'backcolour',
                  'bold', 'italic']
_EVENT_COLUMNS = ['layer', 'start', 'end', 'style', 'name', 'marginl', 'marginr', 'marginv', 'effect', 'text']
_TAG = re.compile(r'\\(fn[^\\}]*|r[^\\}]*|b\d*(?![A-Za-z])|i\d*(?![A-Za-z])|p\d+)')
_OWN = re.compile(r'^;\s*letitedit-font(file|sdir):\s*(.+?)\s*$', re.M)      # written by the ffmpeg importer
# fontconfig's weight scale, for drawtext's font=Family:weight=200
_FC_WEIGHTS = {0: 100, 40: 200, 50: 300, 55: 350, 75: 380, 80: 400, 100: 500, 180: 600, 200: 700, 205: 800, 210: 900}


class Drawn:
    def __init__(self, fetch=True):
        self.files, self.notes, self.key, self.folder, self.fetch = [], [], [], None, fetch

    def add(self, path):
        if path not in self.files:
            self.files.append(path)
            self.key.append(path.name)

    def say(self, note):
        if note not in self.notes:
            self.notes.append(note)
            self.key.append(note)


def option(path):
    """A path as a filter option value: forward slashes, escaped for the option and again for the graph."""
    s = str(path).replace('\\', '/').replace(':', '\\:').replace("'", "\\'")
    return "'" + s.replace("'", "'\\''") + "'"


def _cache():
    return Path(os.environ.get('LETITEDIT_CACHE') or fonts.CACHE) / 'text-fonts'


def _digest(*parts):
    return hashlib.sha1(json.dumps(parts, default=str).encode()).hexdigest()[:20]


# ------------------------------------------------------------------ one face

def _names(path):
    """[(names it answers to, weight, italic)] for each face of a font file."""
    try:
        return _read_names(str(path), os.stat(path).st_mtime_ns)
    except OSError:
        return []


@functools.lru_cache(maxsize=4096)      # a name nobody has is looked for in every installed file
def _read_names(path, changed):
    from fontTools.ttLib import TTCollection, TTFont
    try:
        collection = path.lower().endswith('.ttc')
        with (TTCollection if collection else TTFont)(path, lazy=True) as opened:
            out = []
            for f in opened.fonts if collection else [opened]:
                names = {r.toUnicode().strip().lower() for r in f['name'].names if r.nameID in (1, 4, 6, 16)}
                os2 = f['OS/2'] if 'OS/2' in f else None
                out.append((names, os2.usWeightClass if os2 else 400, bool(os2 and os2.fsSelection & 1)))
            return out
    except Exception:  # noqa: BLE001 - an unreadable font file answers to nothing
        return []


def _named(files, name, weight, italic):
    """The file among `files` with a face called `name`, nearest the weight and slant: (path, weight, italic) or None."""
    want = name.lower()
    hits = [(it != italic, abs(w - weight), str(p), p, w, it) for p in files for names, w, it in _names(p)
            if want in names]
    if not hits:
        return None
    best = min(hits, key=lambda h: h[:3])
    return best[3], best[4], best[5]


def _make(source, name, weight, italic, wght=None):
    """A static face called `name` from a font file (a variable one at weight `wght`; None leaves its default)."""
    source = Path(source)
    if source.suffix.lower() == '.ttc':      # a collection can't be renamed: handed over as it is
        return source
    st = source.stat()
    out = _cache() / 'faces' / (_digest(_VERSION, str(source), st.st_size, st.st_mtime_ns, name, weight, italic, wght)
                                + source.suffix.lower())
    if out.exists():
        return out
    from fontTools.ttLib import TTFont
    with TTFont(str(source)) as opened:
        font = opened
        if wght is not None and 'fvar' in font:
            axes = {a.axisTag: a.defaultValue for a in font['fvar'].axes}
            if 'wght' in axes and axes['wght'] != wght:
                from fontTools.varLib import instancer
                axes['wght'] = wght
                font = instancer.instantiateVariableFont(font, axes)
        _relabel(font, name, int(weight), italic, out.stem[:12])
        out.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=out.parent, suffix='.tmp')
        os.close(fd)
        try:
            font.save(tmp)
            os.replace(tmp, out)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    return out


def _relabel(font, name, weight, italic, unique):
    """Give a loaded face this family name, weight and slant: what the renderer picks it by."""
    bold = weight >= 700
    if 'OS/2' in font:
        os2 = font['OS/2']
        os2.usWeightClass = weight
        os2.fsSelection = (os2.fsSelection & ~0b1100001) | int(italic) | (bold << 5) | ((not italic and not bold) << 6)
    font['head'].macStyle = int(bold) | (int(italic) << 1)
    table = font['name']
    table.names = [r for r in table.names if r.nameID not in (1, 2, 4, 6, 16, 17, 21, 22)]
    sub = ' '.join(w for w, on in (('Bold', bold), ('Italic', italic)) if on) or 'Regular'
    plain = re.sub(r'[^A-Za-z0-9]', '', name) or 'Font'
    for nid, value in ((1, name), (2, sub), (4, f'{name} {weight} {sub}'), (6, f'{plain[:40]}-{unique}')):
        table.setName(value, nid, 3, 1, 0x409)


# ------------------------------------------------------------------ which font a name means

def _fetch(family):
    """A Google Fonts family brought to this PC. One that couldn't be is left alone for a while: a render asks more
    than once, and an offline PC would wait out every attempt."""
    if time.monotonic() - _FAILED.get(family.lower(), -RETRY_S) < RETRY_S:
        return False
    if google_fonts.ensure(family):
        return True
    _FAILED[family.lower()] = time.monotonic()
    return False


def _row(name, fetch):
    """The font library's row for a name such as 'Barlow Condensed ExtraBold' (fetching a Google Fonts family that
    isn't here): (row or None, family, weight in the name, italic in the name, why it isn't there)."""
    family, weight, italic = fonts.parse_name(name)
    row = fonts.family(family)
    if row:
        return row, family, weight, italic, ''
    words = name.partition(':')[0].split()
    while words:
        candidate = ' '.join(words)
        if google_fonts.entry(candidate):
            if not fetch:
                return None, family, weight, italic, "isn't on this PC"
            if _fetch(candidate):
                family, weight, italic = fonts.parse_name(name)
                if not fonts.family(family):       # fetched by another program since the index was read
                    fonts.index(refresh=True)
                    family, weight, italic = fonts.parse_name(name)
                if fonts.family(family):
                    return fonts.family(family), family, weight, italic, ''
            return None, family, weight, italic, "isn't on this PC and couldn't be fetched from Google Fonts just now"
        last = words[-1].lower().replace('-', '')
        if not (last == 'italic' or last in fonts.WEIGHT_WORDS or last.isdigit()):
            break
        words.pop()
    return None, family, weight, italic, "isn't on this PC, and Google Fonts has no family of that name"


def _resolve(name, weight, italic, own, fetch):
    """('files', [font files to hand over]), ('system', []) for one the renderer finds itself, or ('missing', why)."""
    hit = _named(own, name, weight, italic)
    if hit:          # a file given with the text: drawn as that file is
        return 'files', [_make(hit[0], name, max(hit[1], weight), hit[2])]
    row, family, named_weight, named_italic, why = _row(name, fetch)
    if row and row['source'] != 'windows':
        ask = weight if named_weight is None else max(named_weight, weight) if weight > 400 else named_weight
        path, index, variation = fonts.font_file(family, ask, italic or named_italic)
        face = next(f for f in row['faces'] if f['path'] == path and f['index'] == index)
        real = variation.get('wght', face['weight'])
        # labelled no lighter than asked, so the renderer never thickens it into an imitation bold
        return 'files', [_make(path, name, int(max(real, weight)), face['italic'], variation.get('wght'))]
    personal = Path(host.user_fonts())
    if row:
        return _installed([Path(f['path']) for f in row['faces']], personal)
    if name.lower() in _GENERIC:
        return 'system', []
    loose = [p for p in personal.glob('*') if p.suffix.lower() in _FONT_EXT] if personal.is_dir() else []
    installed = {Path(f['path']) for r in fonts.index().values() if r['source'] == 'windows' for f in r['faces']}
    hit = _named(sorted(installed) + loose, name, weight, italic)
    if hit:
        return _installed([hit[0]], personal)
    return 'missing', why


def _installed(files, personal):
    """A font installed on this PC: found by the renderer, except one kept in the person's own font folder, which is
    handed over (as it was when that whole folder was)."""
    mine = sorted({p for p in files if p.parent == personal})
    return ('files', mine) if mine else ('system', [])


def _face(drawn, name, weight, italic, own, fetch):
    """Add what one asked-for font needs to `drawn`. Returns the files handed over (empty: the renderer's own)."""
    name = str(name).strip().lstrip('@').strip()
    if not name:
        return []
    try:
        kind, got = _resolve(name, weight, italic, own, fetch)
    except Exception as ex:  # noqa: BLE001 - a damaged file or a full disk: said, and drawn in the stand-in
        kind, got = 'missing', f"couldn't be prepared ({ex})"
    if kind == 'missing':
        why, got, instead = got, [], "the renderer's default font"
        try:
            kind, files = _resolve(STAND_IN, weight, italic, [], fetch)
            if kind == 'files':        # the stand-in answers to the name that was asked
                slanted = any(face[2] for face in _names(files[0]))
                got, instead = [_make(files[0], name, weight, slanted)], STAND_IN
        except Exception:  # noqa: BLE001 - no stand-in either: the note says the default draws it
            pass
        drawn.say(f"Font '{name}' {why}: this text is drawn in {instead} instead (letitedit_fonts lists the fonts here).")
    for path in got:
        drawn.add(path)
    return got


def _folder(files):
    """A folder holding exactly these font files (libass loads every file in the one it is given)."""
    if not files:
        return None
    entries = sorted((f"{_digest(str(p.parent))[:6]}-{p.name}", p) for p in files)
    folder = _cache() / 'sets' / _digest([(n, p.stat().st_size) for n, p in entries])
    folder.mkdir(parents=True, exist_ok=True)
    for name, source in entries:
        if not (folder / name).exists():
            fd, tmp = tempfile.mkstemp(dir=folder.parent, suffix='.tmp')
            os.close(fd)
            shutil.copyfile(source, tmp)
            os.replace(tmp, folder / name)
    return folder


def height_ratio(name, weight=400, italic=False, file=None):
    """The .ass Fontsize that draws one pixel of drawtext's fontsize, in the font this name draws with (or in `file`):
    libass sizes a face by its Windows ascent and descent, drawtext by its em. None when no such file can be read."""
    from fontTools.ttLib import TTFont
    try:
        index = 0
        if not file:
            got = _face(Drawn(), name, weight, italic, [], True)
            if got:
                file = got[0]
            else:
                family, named_weight, named_italic = fonts.parse_name(name)
                file, index, _ = fonts.font_file(family, named_weight or weight, italic or named_italic)
        with TTFont(str(file), fontNumber=index, lazy=True) as font:
            os2, hhea = font['OS/2'], font['hhea']
            height = os2.usWinAscent + os2.usWinDescent or hhea.ascent - hhea.descent
            return height / font['head'].unitsPerEm
    except Exception:  # noqa: BLE001 - the importer then sizes it as it would Arial
        return None


# ------------------------------------------------------------------ .ass scripts

def _weight(bold):
    try:
        b = int(float(bold))
    except (TypeError, ValueError):
        return 400
    return 700 if b in (-1, 1) else 400 if b <= 0 else b


def requests(script):
    """[(font name, weight, italic)] that an .ass script's shown text is drawn with: its styles and the override tags
    \\fn, \\b, \\i and \\r. A style nothing uses, and a drawn shape (\\p1), ask for nothing."""
    styles, events, section, columns = {}, [], '', None
    for line in str(script).splitlines():
        s = line.strip().lstrip('﻿')
        if s.startswith('['):
            section, columns = s.lower(), None
            continue
        key, sep, rest = s.partition(':')
        key = key.lower()
        if not sep:
            continue
        if key == 'format':
            columns = [c.strip().lower() for c in rest.split(',')]
        elif key == 'style' and 'styles' in section:
            row = dict(zip(columns or _STYLE_COLUMNS, [v.strip() for v in rest.split(',')]))
            styles[row.get('name', '').lstrip('*')] = (row.get('fontname', ''), _weight(row.get('bold', 0)),
                                                       row.get('italic', '0') not in ('', '0'))
        elif key == 'dialogue':
            cols = columns or _EVENT_COLUMNS
            events.append(dict(zip(cols, rest.split(',', len(cols) - 1))))
    out = {}
    if not styles:
        return []
    fallback = styles.get('Default') or next(iter(styles.values()))
    for event in events:
        base = styles.get(event.get('style', '').strip().lstrip('*'), fallback)
        font, weight, italic = base
        drawing = False
        for part in re.split(r'(\{[^}]*\})', event.get('text', '')):
            if part.startswith('{') and part.endswith('}'):
                for tag in _TAG.findall(part):
                    if tag.startswith('fn'):
                        font = tag[2:].strip() if tag[2:].strip() not in ('', '0') else base[0]
                    elif tag.startswith('r'):
                        base = styles.get(tag[1:].strip(), styles.get(event.get('style', '').strip(), fallback))
                        font, weight, italic = base
                    elif tag.startswith('p'):
                        drawing = int(tag[1:]) > 0
                    elif tag.startswith('b'):
                        weight = _weight(tag[1:]) if tag[1:] else base[1]
                    else:
                        italic = tag[1:] != '0' if tag[1:] else base[2]
            elif not drawing and re.sub(r'\\[Nnh]', '', part).strip():
                out[(font, weight, italic)] = None
    return list(out)


def _font_files(folder):
    folder = Path(folder)
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in _FONT_EXT) if folder.is_dir() else []


def document(script, fetch=True):
    """What an .ass script needs to be drawn in the fonts it asks for."""
    drawn = Drawn(fetch)
    own = []
    for kind, value in _OWN.findall(str(script)):
        own += _font_files(value) if kind == 'sdir' else [Path(value)] if Path(value).is_file() else []
    for name, weight, italic in requests(script):
        _face(drawn, name, weight, italic, own, fetch)
    drawn.folder = _folder(drawn.files)
    return drawn


# ------------------------------------------------------------------ filter graphs

def pattern(value):
    """drawtext's font= once unescaped (a fontconfig pattern: 'Montserrat', 'Montserrat ExtraBold',
    'Montserrat:style=Bold', 'Inter:weight=200:slant=italic') as (family, weight, italic)."""
    family, *props = str(value).split(':')
    family = re.sub(r'-\d+(\.\d+)?$', '', family.split(',')[0].replace('\\-', '-')).strip()
    weight, italic = 400, False
    for prop in props:
        key, _, val = prop.partition('=')
        key, val = key.strip().lower(), val.strip().lower()
        if not val:
            key, val = 'style', key
        word = val.replace(' ', '').replace('-', '')
        if key == 'slant':
            italic = italic or word not in ('roman', '0')
        elif key == 'weight' and word.isdigit():
            weight = _FC_WEIGHTS[min(_FC_WEIGHTS, key=lambda w: abs(w - int(word)))]
        elif key in ('style', 'weight'):
            italic = italic or 'italic' in word or 'oblique' in word
            word = word.replace('italic', '').replace('oblique', '')
            weight = fonts.WEIGHT_WORDS.get(word, weight)
    return family, weight, italic


def _filters(text):
    """(start, end) of each filter in a chain or graph: split at the commas and semicolons outside quotes and labels."""
    start, quoted, depth, i = 0, False, 0, 0
    while i < len(text):
        c = text[i]
        if c == '\\':
            i += 2
            continue
        if c == "'":
            quoted = not quoted
        elif not quoted and c in '[]':
            depth = max(0, depth + (1 if c == '[' else -1))
        elif not quoted and not depth and c in ',;':
            yield start, i
            start = i + 1
        i += 1
    yield start, len(text)


_FILTER = re.compile(r'^(\s*(?:\[[^\]]*\]\s*)*(drawtext|ass|subtitles)(?:@\w+)?\s*=)(.*?)((?:\s*\[[^\[\]\'"]*\])*\s*)$',
                     re.S)


def _options(args):
    """The filter's options: (the raw parts, {name: (part index, value)}, positional values)."""
    from letitedit.timeline.edit_import_ffmpeg import _split_top, _unquote
    parts, named, positional = _split_top(args, ':'), {}, []
    for i, part in enumerate(parts):
        m = re.match(r'^\s*([A-Za-z_]\w*)\s*=(.*)$', part, re.S)
        if m:
            named[m.group(1)] = (i, _unquote(m.group(2)))
        else:
            positional.append(_unquote(part))
    return parts, named, positional


def _subtitle_requests(path, force):
    """The fonts a subtitle file asks for as the ass and subtitles filters draw it (force_style included)."""
    from letitedit.timeline.edit_import_ffmpeg import _force_style
    text = Path(path).read_text(encoding='utf-8-sig', errors='replace')
    if '[Events]' in text:
        return requests(_force_style(text, force) if force else text)
    style = {k.strip().lower(): v.strip() for k, _, v in
             (p.partition('=') for p in re.split(r',(?=\s*\w+\s*=)', force or '')) if v}
    weight, italic = _weight(style.get('bold', 0)), style.get('italic', '0') != '0'
    named = [style['fontname']] if style.get('fontname') else []
    named += re.findall(r'<font[^>]*\bface\s*=\s*["\']([^"\']+)', text, re.I)
    return [(n, weight, italic) for n in dict.fromkeys(named)]     # none: FFmpeg's own default style


def _drawtext(drawn, parts, named):
    if 'font' not in named or 'fontfile' in named:
        return False
    index, value = named['font']
    got = _face(drawn, *pattern(value), [], drawn.fetch) or _installed_style(value)
    if not got:
        return False
    parts[index] = f'fontfile={option(got[0])}'
    return True


def _installed_style(value):
    """The file for a font of this PC asked for by more than its family name ('Arial:style=Bold', 'Arial Black'):
    drawtext's own search, which has no configuration on Windows, draws some other font for those."""
    family, weight, italic = pattern(value)
    name, named_weight, named_italic = fonts.parse_name(family)
    row = fonts.family(name)
    if not row or row['source'] != 'windows' or value.strip().lower() == row['family'].lower():
        return []
    if named_weight is not None:
        weight = max(named_weight, weight) if weight > 400 else named_weight
    path, index, _ = fonts.font_file(name, weight, italic or named_italic)
    return [Path(path)] if index == 0 and not str(path).lower().endswith('.ttc') else []


def _subtitles(drawn, parts, named, positional, base):
    name = next((named[k][1] for k in ('filename', 'f') if k in named), positional[0] if positional else '')
    path = Path(name) if os.path.isabs(name) or not base else Path(base) / name
    if not name or path.suffix.lower() not in _SUBTITLES or not path.is_file():
        return False
    given = named.get('fontsdir')
    folder = given and (Path(given[1]) if os.path.isabs(given[1]) or not base else Path(base) / given[1])
    theirs = _font_files(folder) if folder else []
    mine = Drawn(drawn.fetch)
    for request in _subtitle_requests(path, named.get('force_style', (0, ''))[1]):
        _face(mine, *request, theirs, drawn.fetch)
    drawn.notes += [n for n in mine.notes if n not in drawn.notes]
    drawn.key += mine.key
    if not mine.files:
        return False
    value = f'fontsdir={option(_folder(mine.files + theirs))}'
    if given:
        parts[given[0]] = value
    else:
        parts.append(value)
    return True


def graph(text, base=None, fetch=True):
    """A filter chain or graph with its text filters given letitedit's fonts: (text, notes, key). `base`: the folder
    relative subtitle paths are read from."""
    drawn = Drawn(fetch)
    out, done = [], 0
    for start, end in _filters(text):
        found = _FILTER.match(text[start:end])
        if not found:
            continue
        head, name, args, tail = found.groups()
        parts, named, positional = _options(args)
        try:
            changed = (_drawtext(drawn, parts, named) if name == 'drawtext'
                       else _subtitles(drawn, parts, named, positional, base))
        except OSError as ex:        # an unreadable subtitle file or font folder: FFmpeg says what is wrong with it
            drawn.say(f"The fonts for a {name} filter couldn't be read ({ex}).")
            changed = False
        if changed:
            out += [text[done:start], head, ':'.join(parts), tail]
            done = end
    return ''.join(out) + text[done:], drawn.notes, drawn.key
