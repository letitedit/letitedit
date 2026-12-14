"""Protect marks already in the source picture when an edit adds a closer framing.

Only a punch-in that would cut a banner, a caption or a logo on the shot is left out, and the edit's notes always say so.
A picture that is all text (a screen recording, a page, a post), a zoom marked `detail` and the way a shot is fitted
into a video of another shape are left alone."""
from __future__ import annotations

from pathlib import Path

from letitedit.footage import reference
from letitedit.timeline import edit_effects, edit_sync
from letitedit.timeline.edit_script import to_seconds


STILLS = ('.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tif', '.tiff')


def _small(image):
    import cv2
    h, w = image.shape[:2]
    scale = min(1., 640 / max(h, w))
    small = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return w / h, cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)


def _frames(path, times):
    """Seek just the requested source frames, without a render, temporary files or a model."""
    import cv2
    if Path(path).suffix.lower() in STILLS:         # the pinned OpenCV opens no PNG as a video
        import numpy as np
        image = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
        if image is not None:
            yield times[0], *_small(image)
        return
    cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 2])
    try:
        for t in times:
            if t and not cap.set(cv2.CAP_PROP_POS_MSEC, 1000 * t):
                continue
            ok, image = cap.read()
            if ok:
                yield t, *_small(image)
    finally:
        cap.release()


def _motion(effect):
    if isinstance(effect, dict):
        if 'zoom' in effect or 'size_position' in effect:
            return True
        fix = effect.get('fix')
        return fix == 'punch' or isinstance(fix, dict) and fix.get('kind') == 'punch'
    return False


def _rects(effect, w, h, fps):
    """Clip-relative key times and the same rectangles that go to the editor."""
    text = edit_effects.motion_rect(effect, w, h, fps)
    keys = edit_effects.parse_anim(text, fps) or [(0., text)]
    return [(k[0], tuple(map(float, k[1].split()[:4]))) for k in keys]


def _window(rect, aspect, w, h, viewport=(0., 0., 1., 1.)):
    """Visible source fractions. Size and Position centres the fitted source inside its rectangle."""
    x, y, dw, dh = rect
    sh = min(dw / aspect, dh)
    sw = sh * aspect
    x += (dw - sw) / 2
    y += (dh - sh) / 2
    left, top, right, bottom = viewport
    return (left*w - x) / sw, (top*h - y) / sh, (right*w - x) / sw, (bottom*h - y) / sh


def _common_window(rects, aspect, w, h, viewport=(0., 0., 1., 1.)):
    """What every key keeps in view. Compose a punch over a moving crop in two linear passes."""
    left, top, right, bottom = zip(*(_window(r, aspect, w, h, viewport) for r in rects))
    return max(left), max(top), min(right), min(bottom)


def _marks(grey, visible):
    """Look inside the prior portrait framing. Marks already outside it cannot be cut by a punch."""
    if not visible:
        return reference.picture_marks(grey)
    h, w = grey.shape
    x, y, r, b = visible
    x, y, r, b = max(0, round(x*w)), max(0, round(y*h)), min(w, round(r*w)), min(h, round(b*h))
    boxes = reference.picture_marks(grey[y:b, x:r])
    sx, sy = (r - x) / w, (b - y) / h
    return [(x/w + left*sx, y/h + top*sy, x/w + right*sx, y/h + bottom*sy)
            for left, top, right, bottom in boxes]


def _all_text(grey):
    """Six or more lines of text over at least half the height: the text is the picture, and a zoom is how it is read.
    Banners, captions and logos on a shot are fewer and sit together."""
    middles = sorted((top + bottom) / 2 for _, top, _, bottom in reference.picture_marks(grey))
    lines = sum(b - a > .02 for a, b in zip(middles, middles[1:])) + 1
    return bool(middles) and lines >= 6 and middles[-1] - middles[0] >= .5


def _cuts(box, window):
    x, y, r, b = box
    left, top, right, bottom = window
    return x < left or r > right or y < top or b > bottom


def _risk(item, effect, profile, earlier, replaced):
    """None, or a plain reason and whether it is sure enough to leave the zoom out. Ordinary fit/fill, split layouts
    and unchanged filters need no samples."""
    w, h, fps = profile.get('width', 1920), profile.get('height', 1080), profile.get('fps', 30)
    path = item.get('clip')
    if not path or effect.get('rotate') or effect.get('lift'):
        return None
    a, b = 0., None
    rects = []
    if 'fix' not in effect:
        keys = _rects(effect, w, h, fps)
        # A 16:9 source filling 9:16 is already wider than the project. A punch enlarges BOTH axes.
        close = [i for i, (_, (_, _, dw, dh)) in enumerate(keys) if dw > w + .5 and dh > h + .5]
        if not close:
            return None
        if close[0]:
            a = max(a, keys[close[0] - 1][0])
        if close[-1] + 1 < len(keys):
            b = keys[close[-1] + 1][0]
        rects = [keys[i][1] for i in close]
    if not Path(path).is_file():
        return None
    speed = float(item.get('speed', 1))
    start = to_seconds(item.get('in', 0))
    duration = edit_sync.item_len(item)
    b = min(b, duration) if b is not None else duration
    if a >= b:
        return None
    # A zoom added over a portrait reframe acts on the already framed picture.
    base = next((e for e in reversed(earlier) if _motion(e) and 'fix' not in e), None)
    base_rects = [k[1] for k in _rects(base, w, h, fps)] if base else []
    prior = base_rects
    if not prior and replaced and 'fix' not in replaced:
        prior = [k[1] for k in _rects(replaced, w, h, fps)]
    pad = min(.12, (b - a) / 4)
    times = [start + t * speed for t in (a + pad, (a + b) / 2, b - pad)]
    found = read = False
    for t, aspect, grey in _frames(path, times):
        read = True
        if 'size_position' in effect and not prior and abs(aspect * h / w - 1) > .02:
            return None     # how a shot of another shape is fitted into this video
        if _all_text(grey):
            return None
        visible = _window(prior[0], aspect, w, h) if len(prior) == 1 else None
        boxes = _marks(grey, visible)
        if not boxes:
            continue
        found = True
        if not rects:  # fix punch follows a track or action, so the final window can move
            return f'a tracking punch could cut burned-in text or a logo at source {t:.2f}s', True
        if base_rects:
            viewport = _common_window(rects, w / h, w, h)
            window = _common_window(base_rects, aspect, w, h, viewport)
        else:
            window = _common_window(rects, aspect, w, h)
        if any(_cuts(box, window) for box in boxes):
            return f'the closer framing would cut burned-in text, a banner or a logo at source {t:.2f}s', True
    if not read:
        return 'the source frames could not be checked for burned-in text or logos', False
    if not found and reference.logged_text(path, start + a * speed, start + b * speed):
        return 'the footage log reports text here and its edges could not be located', True


def check(item, effect, profile, earlier, replaced=None):
    """(skip, note) for a new effect. A zoom the person asked for is always theirs to keep, and one made to show a
    detail (`detail`) crops on purpose."""
    if not _motion(effect):
        return False, None
    marks = [effect, effect['fix']] if isinstance(effect.get('fix'), dict) else [effect]
    if any(m.get('detail') is True for m in marks):
        return False, None
    requested = any(m.get('user_requested') is True for m in marks)
    try:
        reason = _risk(item, effect, profile, earlier, replaced)
    except (ValueError, TypeError, KeyError):
        # A malformed effect (such as an unknown easing name) still gets the compiler's own error.
        return False, None
    except Exception:  # a broken frame reader must not break a batch of edits
        reason = 'the source could not be checked for burned-in text or logos', False
    if not reason:
        return False, None
    reason, sure = reason
    name = item.get('id', 'clip')
    if requested:
        return False, f"Kept the requested zoom on {name}. Check the frame because {reason}."
    if not sure:
        return False, f"Kept the zoom on {name}. Check the frame because {reason}."
    return True, (f"Skipped the punch-in on {name} because {reason}. To show a detail on purpose, add detail: true "
                  "to the zoom.")


def guard_framing(before, after):
    """Only new main-picture framing. Restore a replaced framing without undoing colour, sound or timing."""
    old = {it.get('id'): it for it in (edit_sync.main_track(before) or {}).get('items', []) if it.get('id')}
    notes = []
    for item in (edit_sync.main_track(after) or {}).get('items', []):
        if not item.get('clip'):
            continue
        effects = item.get('effects') or []
        motion = [e for e in effects if _motion(e)]
        if not motion:
            continue
        # Tightening a take gives its pieces new ids and points 'from' at the parent clip.
        prior = old.get(item.get('id')) or old.get(str(item.get('from')), {})
        previous = [e for e in prior.get('effects') or [] if _motion(e)] if prior.get('clip') == item['clip'] else []
        if motion == previous:
            continue
        kept = []
        for e in effects:
            if not _motion(e):
                kept.append(e)
                continue
            if e in previous:
                previous.remove(e)
                kept.append(e)
                continue
            replaced = next((p for p in previous if p not in motion and ('fix' in p) == ('fix' in e)), None)
            skip, note = check(item, e, after.get('profile') or {}, kept, replaced)
            if note:
                notes.append(note)
            if not skip:
                kept.append(e)
            elif replaced:
                kept.append(replaced)
                previous.remove(replaced)
        if kept != effects:
            if kept:
                item['effects'] = kept
            else:
                item.pop('effects', None)
    return notes
