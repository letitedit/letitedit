"""The 4:5 page of a still (feed_4x5, 1080x1350, contract 1.8), laid out for its own shape.

It shares the 9:16 page's crop, type and panel rules (still_draw.py): every face whole, words at least 16 px at phone
width, nothing under a covered area, words clear of faces. What differs is the arrangement:
photo, photo_dump   one full picture; the title's panel is only as wide as its words (up to two lines)
before_after, this_or_that   the two pictures side by side or one above the other, whichever keeps more of them
quote               over the full picture when it fits clear of faces, else a picture with a card
fact_card           a picture with a card below or beside it; without a picture a quote or fact card fills the page, larger
"""
from __future__ import annotations

import copy
import math

from PIL import Image, ImageDraw

import letitedit.catalogs.fonts as fonts
import letitedit.catalogs.platforms as platforms
import letitedit.studio.still_draw as drawing
import letitedit.studio.state as state

SIZE = 'feed_4x5'
W, H = drawing.SIZE[SIZE]
SCREEN_H = drawing.SIZE['story_9x16'][1]      # a full-screen app shows a 4:5 picture in the middle of its 9:16 screen
GAP = 8                                       # between the two pictures of a pair
PAD = 28                                      # inside a card
PANEL = '#101820'
MIN_PX = 48                                   # 16 px at phone width, as on the 9:16 page
CARD_PX, PICTURE_CARD_PX = 104, 78
SMALLER = (78, 62, 50)                        # a panel's type, tried again smaller when it doesn't fit clear of faces
# A picture beside a card: the smallest type allowed, and the picture's share of the page. Last, what the longest facts
# and the closest faces need.
SPLITS = [(64, .58), (64, .5), (64, .42), (MIN_PX, .5), (MIN_PX, .58), (MIN_PX, .42), (MIN_PX, .36), (MIN_PX, .66)]
ASIDES = (.46, .4)                            # a narrow card beside a close face, when no card below it works
HEADROOM = .18                                # of a face's size, kept around it where the picture allows


def _id(target):
    return target['id'] if isinstance(target, dict) else target


def _makes(target):
    """The still sizes a platform's profile lists (none when it lists none)."""
    profile = platforms.load(_id(target)) or {}
    return set(((profile.get('images') or {}).get('sizes') or {}).get('value') or {})


def platforms_for(size, inp):
    """The platforms whose covered areas this size keeps clear. A job for one size: all of them. A job for both: those
    whose profile lists this size, and those that list neither."""
    wanted = inp.get('platforms') or []
    sizes = set(inp.get('sizes') or [])
    if len(sizes) < 2:
        return wanted
    makes = [(p, _makes(p)) for p in wanted]
    return [p for p, own in makes if size in own or not own & sizes]


def covered(target):
    """A platform's covered areas on the 4:5 picture, in pixels. A platform that shows 4:5 gives them for that picture;
    one that doesn't (a Story, TikTok) shows the picture in the middle of its 9:16 screen."""
    try:
        profile = platforms.load(_id(target))
    except (OSError, KeyError, ValueError) as exc:
        raise state.StudioError('platform_unknown', f'Unknown platform {_id(target)}. Choose a listed platform.',
                                retry='after_change') from exc
    zones = ((profile or {}).get('safe_zones') or {}).get('value')
    if zones is None:
        raise state.StudioError('platform_unknown', f'No covered-area profile for {_id(target)}. Choose another platform.',
                                retry='after_change')
    tall, top = (H, 0) if SIZE in _makes(target) else (SCREEN_H, (SCREEN_H - H) / 2)
    out = []
    for r in zones:
        y1, y2 = max(0, r['y'] * tall - top), min(H, (r['y'] + r['h']) * tall - top)
        if y2 > y1:
            out.append((r['x'] * W, y1, r['w'] * W, y2 - y1))
    return out


def clear_zone(inp):
    """The largest rectangle clear of them all. A feed covers none of the picture, so no platform leaves the margins."""
    return drawing.largest_clear([r for p in platforms_for(SIZE, inp) for r in covered(p)], W, H)


def covered_notes(inp):
    """What the checks say about a 4:5 set's covered areas."""
    if SIZE not in (inp.get('sizes') or []):
        return []
    out = ['feed_4x5: a feed platform with no published covered areas is taken as covering none of the picture.']
    centred = [_id(p) for p in platforms_for(SIZE, inp) if SIZE not in _makes(p)]
    if centred:
        out.append(f'feed_4x5: covered areas of {", ".join(centred)} taken with the picture in the middle of a 9:16 '
                   'screen.')
    return out


def wrap(text, width, font):
    """The lines of one paragraph, or None when a word is wider than the width."""
    draw, lines, line = ImageDraw.Draw(Image.new('RGB', (1, 1))), [], ''
    for word in text.split():
        if draw.textlength(word, font=font) > width:
            return None
        candidate = (line + ' ' + word).strip()
        if draw.textlength(candidate, font=font) <= width:
            line = candidate
        else:
            lines.append(line)
            line = word
    return lines + [line] if line else lines


def fit(paragraphs, width, height, family, largest, smallest=MIN_PX):
    """The largest type at which every paragraph fits: [(lines, font, px, line height, space above)] and its height.
    paragraphs: (text, scale, space above in lines)."""
    for base in range(largest, smallest - 1, -2):
        laid, total = [], 0
        for text, scale, gap in paragraphs:
            px = max(MIN_PX, round(base * scale))
            font = fonts.pil_font(family, px, weight=700)
            lines = []
            for part in text.splitlines():
                wrapped = wrap(part, width, font)
                if wrapped is None:
                    lines = None
                    break
                lines += wrapped
            if lines is None:
                laid = None
                break
            line_h, above = math.ceil(px * 1.3), round(gap * base) if laid else 0
            laid.append((lines, font, px, line_h, above))
            total += above + len(lines) * line_h
        if laid and total <= height:
            return laid, total
    raise state.StudioError('invalid_job', 'The words do not fit at a readable phone size. Shorten them.',
                            retry='after_change')


def band(zone, occupied):
    """The tallest full-width part of the zone clear of what is already placed."""
    x, y, w, h = zone
    edges = sorted({y, y + h, *[v for o in occupied for v in (o[1] - 16, o[1] + o[3] + 16) if y < v < y + h]})
    best = max(((b - a, a) for a in edges for b in edges if b > a
                and not any(drawing.overlap((x, a, w, b - a), o) for o in occupied)), default=None)
    if not best:
        raise state.StudioError('render_failed', 'Other text fills the card. Remove a text overlay.', retry='after_change')
    return x, math.ceil(best[1]), w, math.floor(best[0])


def card(canvas, item, area, paragraphs, family, largest, smallest=MIN_PX, occupied=(), sticker=None):
    """Centre the words in the free band. Find the smallest change that would let the words fit."""
    def layout(blocked):
        box = band(area, blocked)
        return box, fit(paragraphs, box[2] - 2 * PAD, box[3] - 2 * PAD, family, largest, smallest)

    try:
        box, (laid, total) = layout([sticker, *occupied] if sticker else occupied)
    except state.StudioError as problem:
        if not sticker and not occupied:
            raise
        alternatives = []
        if sticker:
            alternatives.append((occupied, drawing.STICKER_TEXT))
        if occupied:
            alternatives.append(([sticker] if sticker else (),
                                 'Other text leaves too little room on the card. Remove a text overlay.'))
        if sticker and occupied:
            alternatives.append(((), 'The text overlays and sticker each leave too little room on the card. '
                                     'Remove the overlays and turn off sticker_room.'))
        message = problem.message
        for blocked, advice in alternatives:
            try:
                layout(blocked)
            except state.StudioError as remaining:
                message = remaining.message
            else:
                message = advice
                break
        raise state.StudioError(problem.code, message, retry=problem.retry) from problem
    x, y, w, h = box
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((x, y, x + w, y + h), radius=18, fill=PANEL)
    at = y + (h - total) // 2
    for lines, font, px, line_h, above in laid:
        at += above
        for line in lines:
            draw.text((x + PAD, at + (line_h - px) // 2), line, font=font, fill='white', anchor='lt')
            at += line_h
    item['box'] = {'x': x / W, 'y': y / H, 'w': w / W, 'h': h / H}
    px = min(row[2] for row in laid)
    return box, {'font_px': px, 'phone_px': px / 3, 'contrast_ratio': 17.9}


def paste(canvas, picture, rect, shift=None):
    """still_draw.paste, the crop leaving room around each face where the picture allows it. shift: 'up' or 'down'
    moves the crop until the faces are at the top or bottom of rect, to leave the rest to words. The faces' own boxes."""
    faces = picture['judgment']['faces']
    for face in faces:
        drawing.normal_box(face)
    roomy = []
    for x, y, w, h in faces:
        x1, y1 = max(0, x - w * HEADROOM), max(0, y - h * HEADROOM)
        roomy.append([x1, y1, min(1, x + w * (1 + HEADROOM)) - x1, min(1, y + h * (1 + HEADROOM)) - y1])
    with Image.open(picture['working']) as image:
        sw, sh = image.size
        try:
            (x, y, w, h), _ = drawing.crop_geometry(image.size, rect, picture['judgment']['subject'], roomy)
        except state.StudioError:
            roomy = faces
            (x, y, w, h), _ = drawing.crop_geometry(image.size, rect, picture['judgment']['subject'], faces)
        if shift and faces:
            y = min(f[1] for f in roomy) * sh if shift == 'up' else max(f[1] + f[3] for f in roomy) * sh - h
            y = max(0, min(sh - h, y))
        canvas.paste(image.convert('RGB').resize((rect[2], rect[3]), Image.Resampling.LANCZOS, box=(x, y, x + w, y + h)),
                     (rect[0], rect[1]))
    scale = rect[2] / w
    return [(rect[0] + (f[0] * sw - x) * scale, rect[1] + (f[1] * sh - y) * scale, f[2] * sw * scale, f[3] * sh * scale)
            for f in faces]


def kept(picture, rect):
    """How much of a picture a full-bleed crop to rect keeps, 0 to 1."""
    with Image.open(picture['working']) as image:
        a, b = image.width / image.height, rect[2] / rect[3]
    return min(a, b) / max(a, b)


def arrangements(pictures):
    """A pair's two arrangements, the one that keeps more of its worse-kept picture first."""
    half_w, half_h = (W - GAP) // 2, (H - GAP) // 2
    beside = [(0, 0, half_w, H), (W - half_w, 0, half_w, H)]
    stacked = [(0, 0, W, half_h), (0, H - half_h, W, half_h)]
    out = [('beside', beside), ('stacked', stacked)]
    return sorted(out, key=lambda one: -min(kept(p, r) for p, r in zip(pictures, one[1])))


def paragraphs_of(kind, text):
    if kind == 'quote':
        out = [(text['quote'], 1, 0)]
        if text.get('attribution'):
            out.append(('— ' + text['attribution'], .72, .5))
        return out
    return [(text['title'], 1, 0)] + [(line, .8, .45) for line in text['lines']]


def ways(data):
    """The arrangements to try for one page, best first: the first that keeps every rule is drawn."""
    kind = data['layout']
    if kind in ('before_after', 'this_or_that'):
        return arrangements(data['pictures'])
    if kind in ('photo', 'photo_dump'):
        return [('full', None), ('full', 'up'), ('full', 'down')]
    if not data['pictures']:
        return [('card', None)]
    over = [('over', None), ('over', 'up'), ('over', 'down')] if kind == 'quote' else []
    return over + [('split', one) for one in SPLITS] + [('aside', one) for one in ASIDES]


def sticker_spots(zone, wanted):
    """Where a sticker's clear space may be: the bottom as on the 9:16 page, else the top, else the middle."""
    if not wanted:
        return [None]
    x, y, w, h = zone
    return [(x + 100, top, w - 200, 240) for top in (y + h - 260, y + 20, y + (h - 240) // 2)]


def render(data, page, inp, overlay_items):
    """One 4:5 page, as still.render_page gives for 9:16. If another arrangement fits the text except for the
    sticker, report that fix rather than telling the caller to shorten the text for the first arrangement."""
    zone = clear_zone(inp)
    first = None
    blocked_ways = []
    for way in ways(data):
        sticker_blocked = False
        for sticker in sticker_spots(zone, inp.get('sticker_room')):
            try:
                return attempt(data, page, overlay_items, zone, way, sticker)
            except state.StudioError as problem:
                first = first or problem
                if sticker and problem.message == drawing.STICKER_TEXT:
                    sticker_blocked = True
        if sticker_blocked:
            blocked_ways.append(way)
    if first.message not in (drawing.STICKER_FACE, drawing.STICKER_TEXT):
        for way in blocked_ways:
            try:
                attempt(data, page, overlay_items, zone, way, None)
            except state.StudioError:
                continue
            raise state.StudioError(first.code, drawing.STICKER_TEXT, retry=first.retry) from first
    raise first


def attempt(data, page, overlay_items, zone, way, sticker):
    background = data.get('background') or PANEL
    if not isinstance(background, str) or len(background) != 7 or not background.startswith('#') or any(
            c not in '0123456789abcdefABCDEF' for c in background[1:]):
        background = PANEL
    canvas = Image.new('RGB', (W, H), background)
    (name, detail), kind, text, family = way, data['layout'], data['text'], data['font']
    faces, placed, measurements, occupied = [], [], [], []

    def show(picture, rect, shift=None):
        faces.extend(paste(canvas, picture, rect, shift))
        if sticker and any(drawing.overlap(sticker, f) for f in faces):
            raise state.StudioError('render_failed', drawing.STICKER_FACE, retry='after_change')

    def panel(item, area, prefer, most, hug):
        problem = None
        for lines, largest in ([(1, SMALLER[0])] if hug else []) + [(most, size) for size in SMALLER]:
            try:            # a short line stays one line
                return item, drawing.place_text(canvas, item, area, faces, family, prefer, occupied=occupied, most=lines,
                                                hug=hug, largest=largest, sticker=sticker)
            except state.StudioError as exc:
                problem = exc
        raise problem

    def note(item, done):
        rect, measure = done
        occupied.append(rect)
        measurements.append(measure)
        placed.append(item)

    def item_of(key, words):
        return {'id': f'txt-{page + 1}-{key}-4x5', 'kind': 'on_screen', 'start': 0, 'end': 0, 'text': words,
                'editable': 'remake'}

    def put(key, words, area, prefer, most=5, hug=True):
        note(*panel(item_of(key, words), area, prefer, most, hug))

    def overlays():
        for entry in overlay_items:
            item = copy.deepcopy(entry)
            item['id'] += f'-p{page + 1}-4x5'
            if any(f['applied'] for f in item['overlay']['files']):
                note(*panel(item, zone, item['overlay'].get('placement', 'bottom'), 5, True))
            else:
                placed.append(item)

    x, y, w, h = zone
    prefer = data['placement']
    if name in ('full', 'over'):
        show(data['pictures'][page if kind == 'photo_dump' else 0], (0, 0, W, H), detail)
        if name == 'over':
            put('quote', '\n'.join(p[0] for p in paragraphs_of(kind, text)), zone, prefer, hug=False)
        elif text.get('title'):
            put('title', text['title'], zone, prefer, most=2)
        overlays()
    elif name == 'beside':
        for picture, rect in zip(data['pictures'], detail):
            show(picture, rect)
        right = detail[1][0]
        columns = [(x, y, right - GAP - 12 - x, h), (right + 12, y, x + w - right - 12, h)]
        keys = ('before', 'after') if kind == 'before_after' else ('left', 'right')
        if kind == 'this_or_that':
            put('question', text['question'], zone, 'top', most=3)
        for key, column in zip(keys, columns):
            put(key, text[key], column, prefer)
        overlays()
    elif name == 'stacked':
        for picture, rect in zip(data['pictures'], detail):
            show(picture, rect)
        low = detail[1][1]
        halves = [(x, y, w, low - GAP - 12 - y), (x, low + 12, w, y + h - low - 12)]
        if kind == 'before_after':
            for key, half in zip(('before', 'after'), halves):
                put(key, text[key], half, prefer)
        else:
            put('question', text['question'], zone, 'top' if prefer == 'top' else 'centre', most=3)
            put('left', text['left'], halves[0], 'bottom' if prefer == 'top' else 'top')
            put('right', text['right'], halves[1], 'bottom')
        overlays()
    else:
        area, largest, smallest = zone, CARD_PX, MIN_PX
        if name == 'split':
            smallest, share = detail
            largest, tall = PICTURE_CARD_PX, round(H * share)
            show(data['pictures'][0], (0, H - tall if prefer == 'top' else 0, W, tall))
            top, bottom = (y, min(y + h, H - tall - 24)) if prefer == 'top' else (max(y, tall + 24), y + h)
            area = (x, top, w, bottom - top)
        elif name == 'aside':
            largest, wide = PICTURE_CARD_PX, round(W * detail)
            show(data['pictures'][0], (0, 0, wide, H))
            area = (wide + 24, y, x + w - wide - 24, h)
        overlays()
        item = item_of('quote' if kind == 'quote' else 'facts',
                       '\n'.join(p[0] for p in paragraphs_of(kind, text)))
        note(item, card(canvas, item, area, paragraphs_of(kind, text), family, largest, smallest, occupied, sticker))
        placed.insert(0, placed.pop())
    return canvas, placed, measurements, faces, sticker
