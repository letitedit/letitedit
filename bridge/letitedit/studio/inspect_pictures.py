"""Conservative OCR attribution on sampled pictures. A sampled miss never clears a video."""
from __future__ import annotations

import bisect
import re
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

from letitedit.core import media
from letitedit.footage import ocr
from letitedit.studio import delivery, media_privacy, state

EDITORS = {s.lower(): s for s in ('CapCut', 'InShot', 'KineMaster', 'VivaVideo', 'Filmora')}
BRANDS = {**EDITORS, 'tiktok': 'TikTok', 'canva': 'Canva'}
CREDIT = re.compile(rf'(?:made|edited|created) (?:with|in|on) ({"|".join(BRANDS)})', re.I)
CUT_ABOVE = 0.3         # shot_log's reading (ffmpeg's scene change on a small picture)


def cut_times(video, duration):
    """Hard cuts, from a decode that must reach the end: a count from half a file is no measurement."""
    run = subprocess.run([str(media.ffmpeg()), '-hide_banner', '-nostdin', '-threads', '4', '-i', str(video), '-map', '0:V:0',
                          '-an', '-sn', '-dn', '-vf', f"scale=160:-2,select='gt(scene,{CUT_ABOVE})',showinfo", '-f', 'null',
                          '-'], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if run.returncode:
        raise state.StudioError('source_unreadable', 'The video could not be decoded through its last shot.')
    times = {float(x) for x in re.findall(r'pts_time:([\d.]+)', run.stderr)}
    return sorted(t for t in times if 0 < t < duration)


def sample_times(duration, fps, cuts):
    last = max(0, duration - 1.5 / (fps or 30))         # inside the last frame, whatever the container rounds to
    grid = list(np.linspace(0, last, min(24, max(min(6, int(duration) + 1), 2, int(duration / 4) + 2))))
    selected = [cuts[i] for i in np.linspace(0, len(cuts) - 1, min(2, len(cuts)), dtype=int)]
    for cut in selected:
        grid.extend(cut + offset for offset in (-0.7, -0.22, 0.22, 0.7))
    grid.extend(last - offset for offset in (2, 1.25, 0.8, 0.35, 0))
    return sorted({round(min(last, max(0, at)), 3) for at in grid})


def frame(video, at, dst, hdr):
    vf = [delivery.TONEMAP] if hdr in ('pq', 'hlg') else []
    vf.append('scale=800:800:force_original_aspect_ratio=decrease:force_divisible_by=2')
    cmd = [str(media.ffmpeg()), '-v', 'error', '-nostdin', '-y', '-threads', '2', '-filter_threads', '1',
           '-ss', str(at), '-i', str(video), '-map', '0:V:0', '-an', '-sn', '-dn', '-frames:v', '1', '-vf',
           ','.join(vf), '-threads', '1', '-q:v', '3', '-map_metadata', '-1', str(dst)]
    subprocess.run(cmd, capture_output=True, timeout=30)
    if not dst.is_file() or not dst.stat().st_size:
        return False            # a container can end after its last frame
    media_privacy.ensure_clean(dst)
    return True


def _pos(box):
    x, y, r, b = box
    if r - x > 0.52 or b - y > 0.12:
        return None
    horiz = 'left' if x < 0.11 and r < 0.58 else 'right' if r > 0.89 and x > 0.42 else None
    vert = 'top' if y < 0.17 else 'bottom' if b > 0.83 else None
    return f'{vert} {horiz}' if horiz and vert else None


def _brand(line, lines):
    text = ' '.join(line['text'].split())
    match = CREDIT.fullmatch(text)
    if match:
        return BRANDS[match[1].lower()]
    if text.lower() in EDITORS:
        return EDITORS[text.lower()]        # an editing app's bare name counts only when held for most of the video
    # A TikTok wordmark is normally paired with an account. Neither part is evidence on its own.
    if text.casefold() == 'tiktok' and line.get('brand_colours'):
        x, y, r, b = line['box']
        for other in lines:
            ox, oy, right, _ = other['box']
            if (re.fullmatch(r'@[\w.]{2,32}', other['text']) and 0 <= oy-b < 1.2*(b-y)
                    and (abs(ox-x) < 0.03 or abs(right-r) < 0.03)):
                return 'TikTok'
    return None


MISSES = 2      # sampled pictures in a row the text reader may miss a line that then stands where it stood


def _observations(rows):
    """Runs of the same line read at the same position."""
    active, finished = {}, []
    for n, row in enumerate(rows):
        for line in row['lines']:
            text = line['text'].strip().casefold()
            if not text or len(text) > 200:
                continue
            seq, seen = active.get(text, ([], n))
            if seq and (n - seen > MISSES + 1 or max(abs(a-b) for a, b in zip(seq[0][1]['box'], line['box'])) > 0.014):
                finished.append(seq)
                seq = []
            active[text] = (seq + [(row, line)], n)
    return finished + [seq for seq, _ in active.values()]


def _changed_background(a, b, box):
    if a['shot'] == b['shot']:
        return False
    delta = np.abs(a['thumb'] - b['thumb'])
    left, top, right, bottom = (round(n * 48) for n in box)
    near = delta[max(0, top-5):min(48, bottom+5), max(0, left-5):min(48, right+5)]
    return near.size and delta.mean() >= 18 and near.mean() >= 15


def _wordmark_pair(seq):
    for (a, first), (b, second) in zip(seq, seq[1:]):
        if not _changed_background(a, b, first['box']):
            continue
        ink, other = first.get('ink'), second.get('ink')
        if ink is None or other is None:
            continue
        if np.count_nonzero(ink & other) / max(1, np.count_nonzero(ink | other)) >= 0.75:
            return a, b
    return None


def watermark(sequences, frames):
    """An app's credit in a corner, in fixed and matching lettering while the picture behind it changes across a cut. A bare
    app name (a tutorial's label, a shirt) is one only when it stays for most of the video."""
    for seq in sorted(sequences, key=lambda s: s[-1][0]['at'] - s[0][0]['at'], reverse=True):
        first, line = seq[0]
        last = seq[-1][0]
        if len(seq) < 3 or last['at'] - first['at'] < 1.0:
            continue
        pos = _pos(line['box'])
        brand = _brand(line, first['lines'])
        if pos and brand and all(_brand(ln, row['lines']) == brand for row, ln in seq):
            if line['text'].strip().lower() in EDITORS and len(seq) < 0.7 * frames:
                continue
            pair = _wordmark_pair(seq)
            if pair:
                return {'what': f'{brand} watermark, {pos}', 'start': first['at'], 'end': last['at'],
                        'frames': [ref(row) for row in pair]}
    return None


def lettering(image, line):
    """Bright glyph shape, and the small cyan/red offset of a TikTok mark beside its word."""
    x, y, r, b = line['box']
    w, h = image.size
    box = (round(x*w), round(y*h), round(r*w), round(b*h))
    if box[2] <= box[0] or box[3] <= box[1]:
        return
    ink = np.asarray(image.crop(box).convert('L').resize((96, 24))) > 190
    if 0.07 <= ink.mean() <= 0.68:
        line['ink'] = ink
    if line['text'].strip().casefold() == 'tiktok':
        size = box[3] - box[1]
        patch = np.asarray(image.crop((box[0]-2*size, box[1]-size//2, box[0], box[3]+size//2)).convert('RGB'))
        red, green, blue = np.moveaxis(patch.astype(int), 2, 0)
        line['brand_colours'] = ((red > green + 65) & (red > 150)).sum() >= 4 and (
            (green > red + 65) & (blue > red + 65) & (green > 140)).sum() >= 4


def ref(row):
    return {'path': 'evidence/' + row['file'], 'at': row['at']}


def end_card(rows, cuts, duration, fps):
    if not rows or not cuts:
        return None
    start = cuts[-1]
    if not 0.8 <= duration - start <= 6.0:
        return None
    tail = [row for row in rows if row['at'] > start + 0.1]
    if (len(tail) < 3 or tail[-1]['at'] - tail[0]['at'] < 0.65
            or duration - tail[-1]['at'] > max(0.12, 2 / (fps or 30))):
        return None
    brand = None
    for row in tail:
        # Other text, a busy background, or an uncorroborated brand name can be the owner's own card.
        lines = row['lines']
        if not lines or len(lines) > 2 or row['flat'] < 0.94:
            return None
        if np.mean(np.abs(row['thumb'] - tail[-1]['thumb'])) > 1.8:
            return None
        text = ' '.join(' '.join(line['text'].split()) for line in lines)
        match = CREDIT.fullmatch(text)
        name = match[1].lower() if match else text.lower()
        if not match and name not in EDITORS or brand and brand != name:
            return None
        brand = name
        x = min(line['box'][0] for line in lines)
        r = max(line['box'][2] for line in lines)
        if abs((x+r)/2 - 0.5) > 0.1 or not all(0.25 < line['box'][1] < 0.73 for line in lines):
            return None
    return {'what': f'{BRANDS[brand]} end card', 'start': tail[0]['at'], 'end': tail[-1]['at'],
            'frames': [ref(tail[len(tail)//2])]}


def pictures(request, scratch):
    video, duration = request['video'], request['duration_s']
    cuts = cut_times(video, duration)
    reply = {'cuts': cuts}
    if not set(request['checks']) & {'watermarks', 'end_cards'}:
        return reply
    rows = []
    try:
        with ocr.Reader(timeout=10) as reader:
            for n, at in enumerate(sample_times(duration, request['fps'], cuts)):
                dst = scratch / f'frame-{n:02d}.jpg'
                if not frame(video, at, dst, request['hdr']):
                    continue
                [reading] = ocr.read([dst], variants=('raw',), reader=reader, scratch=scratch / 'ocr')
                if reading.get('error'):
                    raise ocr.OcrUnavailable('A sampled frame could not be read.')
                lines = reading['lines']
                with Image.open(dst) as image:
                    thumb = np.array(image.convert('L').resize((48, 48)), dtype=np.int16)
                    for line in lines:
                        if _pos(line['box']) and (CREDIT.fullmatch(line['text']) or line['text'].lower() in BRANDS):
                            lettering(image, line)
                rows.append(dict(at=at, file=dst.name, shot=bisect.bisect_right(cuts, at),
                                 lines=lines, thumb=thumb,
                                 flat=float(np.mean(np.abs(thumb - np.median(thumb)) < 9))))
    except (ocr.OcrUnavailable, OSError, subprocess.SubprocessError):
        reply['picture_reason'] = 'The local text reader could not finish reading the sampled pictures.'
        return reply
    sequences = _observations(rows)
    if 'watermarks' in request['checks']:
        reply['watermarks'] = watermark(sequences, len(rows))
    if 'end_cards' in request['checks']:
        reply['end_cards'] = end_card(rows, cuts, duration, request['fps'])
    return reply
