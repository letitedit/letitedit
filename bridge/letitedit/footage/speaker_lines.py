"""Who says one spoken range: its own sound against the file's confident speaker turns.

A turn of letitedit_speakers ends at a pause or after a few seconds, so it can hold two voices. A range here is cut at
the words' own pauses and sentence ends, and every piece is measured by itself: the voice model's similarity, pitch and
timbre, and pitch again in short windows inside the piece. Two confident turns of each voice are the reference."""
from bisect import bisect_left
from collections import defaultdict
import hashlib
import json
import os
import time

import numpy as np

from letitedit.footage import index_tools as it, speaker_confidence as sc

PAUSE_S = .3        # a word gap this long ends a piece
PIECE_S = 3.        # longest piece, as a speaker turn's
MIN_S = 1.5         # a shorter piece is never sure
INSIDE_S, INSIDE_HOP_S = .5, .25
CACHED = 4000       # ranges remembered per file
TOGETHER = 48       # pieces measured in one turn at the PC, about 100 s of speech
VERSION = 1


def pieces(words, breaks=()):
    """Consecutive words as [[word, ...], ...]: a new piece after a pause or a sentence end; a longer one is cut at word
    boundaries, and a rest too short to measure stays with the part before it. breaks: starts of words that begin a
    sentence in a quotation of them, where the words themselves carry no punctuation."""
    groups = []
    for w in words:
        prev = groups[-1][-1] if groups else None
        if prev is None or w['s'] in breaks or w['s']-prev['e'] >= PAUSE_S or str(prev['w']).rstrip('"\'”’)').endswith(('.', '?', '!', '…')):
            groups.append([])
        groups[-1].append(w)
    out = []
    for group in groups:
        parts = [[]]
        for w in group:
            if parts[-1] and w['e']-parts[-1][0]['s'] > PIECE_S:
                parts.append([])
            parts[-1].append(w)
        if len(parts) > 1 and parts[-1][-1]['e']-parts[-1][0]['s'] < MIN_S \
                and parts[-1][-1]['e']-parts[-2][0]['s'] <= PIECE_S*1.5:
            parts[-2].extend(parts.pop())
        out += parts
    return out


def _json(path):
    try:
        return json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return None


def references(file):
    """{speaker id: [(start, end, embedding, signature), ...]} of the file's confident turns, from what
    letitedit_speakers saved. {} when it has not run, or unless every voice in the file has two confident turns, two
    voices or more: a line of a voice without any could only be taken for somebody else's."""
    data = _json(it._assign_file(file)) or {}
    segments = [s for s in data.get('segments', []) if len(s) > 4 and isinstance(s[4], dict)]
    if not any(s[4].get('sure') for s in segments) or len(segments) != len(data['segments']):
        return {}
    key = hashlib.sha1(json.dumps([[s[0], s[1]] for s in segments]).encode()).hexdigest()[:12]
    signatures = _json(it.acoustic_file(file, key))
    try:
        emb = it._load(it.INDEX/'voice'/f'{it._key(file)}-ecapa-{key}-v{it.VERSION}.npz')['emb'].astype(float)
    except (OSError, ValueError, KeyError):
        return {}
    if not signatures or not len(signatures) == len(emb) == len(segments):
        return {}
    refs = defaultdict(list)
    for s, e, sig in zip(segments, emb, signatures):
        if s[4].get('sure') and sig:
            refs[s[2]].append((s[0], s[1], e, np.array(sig)))
    voices = {s[2] for s in segments}
    return dict(refs) if len(voices) >= 2 and all(len(refs[v]) >= 2 for v in voices) else {}


def judge(span, emb, signature, inside, refs, overlaps=()):
    """{id, sure, reasons, similarity, runner_up, pitch_hz} of one piece. inside: [(time, signature)] of its windows."""
    a, b = span
    reasons = []
    refs = {k: [r for r in v if r[1] <= a+.05 or r[0] >= b-.05] for k, v in refs.items()}
    if any(len(v) < 2 for v in refs.values()):
        return dict(id=None, sure=False, reasons=['fewer than two other confident turns for each voice'])
    if b-a < MIN_S:
        reasons.append('shorter than 1.5 s')
    if any(a < y and b > x for x, y in overlaps):
        reasons.append('recognized word times overlap')
    speaker, row = None, {}
    if emb is None:
        reasons += [] if reasons else ['the voice was not measured']
    else:
        centres = {k: np.mean([r[2] for r in v], axis=0) for k, v in refs.items()}
        scores = sorted(((float(emb @ c)/np.linalg.norm(c), k) for k, c in centres.items()), reverse=True)
        speaker = scores[0][1]
        row = dict(similarity=round(scores[0][0], 3), runner_up=round(scores[1][0], 3))
        if scores[0][0] < sc.SIMILARITY or scores[0][0]-scores[1][0] < sc.MARGIN:
            reasons.append('weak or close voice model scores')
    tones = {k: np.median([r[3] for r in v], axis=0) for k, v in refs.items()}
    if signature is None:
        reasons.append('too little stable voiced audio')
    else:
        vote = sc.acoustic_vote(np.array(signature), tones)[0]
        row['pitch_hz'] = signature[0]
        if vote is None:
            reasons.append('pitch or spectrum does not distinguish the voices')
        elif speaker and vote != speaker:
            reasons.append('voice model and acoustic reference disagree')
    other = next((t for t, s in inside if speaker and sc.acoustic_vote(np.array(s), tones)[0] not in (None, speaker)), None)
    if other is not None:
        reasons.append(f'another voice may speak at {other:.1f} s')
    return dict(id=speaker, sure=bool(speaker and not reasons), reasons=reasons, **row)


def _measured(file, spans, wait_s=None, until=None):
    """{span: {emb, sig, inside}} of pieces, remembered per file and range. Only a missing piece is decoded or embedded.
    With wait_s nothing is ever downloaded, and from `until` (time.monotonic) on the rest is left out."""
    path = it.INDEX/'voice'/f'{it._key(file)}-ranges-v{VERSION}.json'
    known = _json(path) or {}
    name = lambda s: f'{s[0]:.3f}-{s[1]:.3f}'
    new, done = [s for s in spans if name(s) not in known], False
    try:
        for k in range(0, len(new), TOGETHER):
            left = None if until is None else until-time.monotonic()
            if left is not None and left <= 0:
                break
            part = new[k:k+TOGETHER]
            long_ = [s for s in part if s[1]-s[0] >= MIN_S]
            embs = {}
            if long_:
                out = path.with_name(f'{path.stem}.{os.getpid()}-{hashlib.sha1(str(long_).encode()).hexdigest()[:8]}.npz')
                try:
                    it._worker.ask('ecapa_ranges', wait_s=wait_s if left is None else min(wait_s, left), fetch=wait_s is None,
                                   ffmpeg=str(it.FFMPEG), path=str(file), segments=long_, out=str(out))
                    embs = dict(zip(long_, it._load(out)['emb'].astype(float)))
                finally:
                    out.unlink(missing_ok=True)
            sigs = sc.file_signatures(file, part, it.FFMPEG, inside=(INSIDE_S, INSIDE_HOP_S))
            for s, (sig, inside) in zip(part, sigs):
                known[name(s)] = dict(emb=[round(float(x), 4) for x in embs[s]] if s in embs else None, sig=sig, inside=inside)
            done = True
    except Exception:
        if wait_s is None or not done:
            raise
    finally:
        if done:
            it._atomic_json(path, dict(list(known.items())[-CACHED:]))
    return {s: known[name(s)] for s in spans if name(s) in known}


def measure(file, ranges, wait_s=None, breaks=(), until=None):
    """[{id, sure, reasons, voices, parts}] for source ranges [(start, end), ...] of a file letitedit_speakers measured,
    or None without confident turns to compare with. parts: [{from, to, text, id, sure, reasons, ...}], one per piece.
    A range is sure when every piece is sure of the same voice. wait_s: how long to wait for a busy PC (render_lock.Busy).
    until: the time.monotonic() after which no more is measured; a range left out then is None in the list."""
    refs = references(file)
    if not refs:
        return None
    data = _json(it._assign_file(file))
    words = sorted(data.get('words', []), key=lambda w: w['s'])
    overlaps = sc.overlapping_words(words)
    starts, longest = [w['s'] for w in words], max((w['e']-w['s'] for w in words), default=0)
    rows = []
    for a, b in ranges:
        mine = [w for w in words[bisect_left(starts, a-longest):bisect_left(starts, b)] if a <= (w['s']+w['e'])/2 < b]
        rows.append([(round(max(a, p[0]['s']), 3), round(min(b, p[-1]['e']), 3), ' '.join(str(w['w']) for w in p))
                     for p in pieces(mine, breaks)] or [(round(a, 3), round(b, 3), '')])
    found = _measured(file, sorted({(a, b) for row in rows for a, b, _ in row}), wait_s, until)
    out = []
    for row in rows:
        if any((a, b) not in found for a, b, _ in row):
            out.append(None)
            continue
        parts = []
        for a, b, text in row:
            m = found[a, b]
            parts.append({'from': a, 'to': b, 'text': text,
                          **judge((a, b), np.array(m['emb']) if m['emb'] else None, m['sig'], m['inside'], refs, overlaps)})
        voices = sorted({p['id'] for p in parts if p['sure']})
        sure = all(p['sure'] for p in parts) and len(voices) == 1
        reasons = [] if sure else list(dict.fromkeys(
            (['two voices in the line'] if len(voices) > 1 else []) + [r for p in parts for r in p['reasons']]))
        likely = {p['id'] for p in parts if p['id']}
        out.append(dict(id=next(iter(likely)) if len(likely) == 1 else None, sure=sure, reasons=reasons, voices=voices, parts=parts))
    return out


def report(files, ranges):
    """letitedit_speakers' reply for source ranges of one file. Runs the speakers first when the file has none."""
    file, *more = it._media_files(files)
    if more:
        raise ValueError('lines is about one file')
    ranges = [(float(a), float(b)) for a, b in ranges]
    if any(not 0 <= a < b for a, b in ranges):
        raise ValueError('lines is [[start, end], ...] in source seconds, each start before its end')
    if not it._assign_file(file).is_file():
        it.speakers([file], faces=False)
    rows = measure(file, ranges)
    if rows is None:
        return {'file': file, 'lines': [], 'reason': 'fewer than two voices have two confident turns in this file'}
    return {'file': file, 'lines': [{'start': a, 'end': b, **row} for (a, b), row in zip(ranges, rows)],
            'confident_turns': {k: len(v) for k, v in references(file).items()}}
