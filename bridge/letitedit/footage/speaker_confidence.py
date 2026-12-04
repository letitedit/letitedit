"""Independent pitch and spectral evidence for an ECAPA speaker assignment."""
from collections import defaultdict
import subprocess

import numpy as np
from letitedit.core.voice_pitch import yin


# What the voice model has to show for a piece of speech to be sure: how like its speaker, and how much more than the next
SIMILARITY, MARGIN = .55, .15


def signature(samples):
    """Median voiced pitch (Hz) and relative power (dB) in five speech bands."""
    if len(samples) < 1600:
        return None
    from scipy.signal import butter, sosfilt
    speech = sosfilt(butter(3,[95,3200],fs=16000,btype='bandpass',output='sos'), samples)
    n = len(speech)//160
    db = 10*np.log10(np.mean(speech[:n*160].reshape(n,160)**2, axis=1)+1e-12)
    active = db >= min(np.percentile(db,90)-1, max(np.percentile(db,20)+6, np.percentile(db,90)-16))
    f0 = yin(speech, n, 65, 430)        # one estimator everywhere: the same footage is sure, or not, on every install
    voiced = np.flatnonzero(active & np.isfinite(f0) & (np.arange(n)*160+512 <= len(samples)))
    if len(voiced) < 12:
        return None
    # Occasional octave slips need not invalidate a whole phrase. Keep a single dominant voiced range.
    centre = np.median(f0[voiced])
    stable = voiced[abs(12*np.log2(f0[voiced]/centre)) <= 5]
    if len(stable) < max(12, .75*len(voiced)):
        return None
    voiced = stable
    frames = np.lib.stride_tricks.sliding_window_view(samples, 512)[voiced*160]
    power = abs(np.fft.rfft(frames*np.hanning(512), axis=1))**2
    edges = np.searchsorted(np.fft.rfftfreq(512, 1/16000), [80, 300, 650, 1300, 2500, 4800])
    bands = np.stack([power[:, a:b].sum(axis=1) for a, b in zip(edges, edges[1:])], axis=1)
    relative = bands / np.maximum(bands.sum(axis=1, keepdims=True), 1e-12)
    return [round(float(np.median(f0[voiced])), 1),
            *np.median(10*np.log10(relative.clip(1e-6)), axis=0).round(2).tolist()]


def file_signatures(file, spans, ffmpeg, inside=None):
    """Decode nearby turns together in bounded windows. Missing sound gives no evidence. With inside=(length, hop) each
    result is (signature, [[time, signature], ...] of the windows inside that span)."""
    result = [(None, []) if inside else None]*len(spans)
    order = sorted(range(len(spans)), key=lambda i: spans[i][0])
    pos = 0
    while pos < len(order):
        first = pos
        start = spans[order[first]][0]
        while pos < len(order) and spans[order[pos]][0] < start + 20:
            pos += 1
        group = order[first:pos]
        end = max(min(spans[i][1], spans[i][0]+8) for i in group)
        try:
            reply = subprocess.run([str(ffmpeg), '-v', 'error', '-nostdin', '-threads', '1', '-ss', str(start),
                                    '-i', str(file), '-t', str(end-start), '-vn', '-ac', '1', '-ar', '16000',
                                    '-threads', '1', '-f', 'f32le', '-'], capture_output=True, timeout=60,
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if reply.returncode:
                continue
            pcm = np.frombuffer(reply.stdout, '<f4')
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
        for i in group:
            a, b = spans[i]
            if b-a <= 8:
                part = pcm[round((a-start)*16000):round((b-start)*16000)]
                result[i] = signature(part)
                if inside:
                    size, hop = (round(x*16000) for x in inside)
                    windows = [(a+k/16000, signature(part[k:k+size])) for k in range(0, max(1, len(part)-size+1), hop)]
                    result[i] = result[i], [[round(t, 2), s] for t, s in windows if s]
    return result


def acoustic_vote(signature, centres):
    """Compare pitch and spectral distance with reference voices independently of the ECAPA similarity."""
    distances = {}
    for key, centre in centres.items():
        pitch = abs(12*np.log2(signature[0]/centre[0]))
        spectrum = np.mean(abs(signature[1:] - centre[1:]))
        distances[key] = dict(pitch_st=round(float(pitch), 2), spectrum_db=round(float(spectrum), 2))
    ranked = sorted(distances, key=lambda k: distances[k]['pitch_st'])
    best, other = distances[ranked[0]], distances[ranked[1]]
    spectral_gap = min(v['spectrum_db'] for k, v in distances.items() if k != ranked[0]) - best['spectrum_db']
    # Broad spectral bands change with the vowel. Require a clear joint margin and abstain on opposing timbre.
    joint_gap = min((v['pitch_st']-best['pitch_st'])/3 + (v['spectrum_db']-best['spectrum_db'])/4
                    for k,v in distances.items() if k != ranked[0])
    if best['pitch_st'] > 4 or other['pitch_st']-best['pitch_st'] < 3 or spectral_gap < -2 or joint_gap < 1:
        return None, distances
    return ranked[0], distances


def overlapping_words(words):
    """Overlapping recognizer times are a reason for doubt, not a claim of two audible voices."""
    end = 0.
    overlaps = []
    for word in sorted(words,key=lambda w:w['s']):
        stop = min(end,word['e'])
        if stop - word['s'] > .08:
            overlaps.append((word['s'],stop))
        end = max(end,word['e'])
    return overlaps


def assess(spans, labels, scores, ids, signatures, minimum, word_overlaps=()):
    """Require separated ECAPA scores and acoustic agreement with other clean turns in this file."""
    overlap = set()
    active = []
    for i in sorted(range(len(spans)), key=lambda j: spans[j][0]):
        active = [j for j in active if spans[j][1] > spans[i][0]]
        for j in active:
            if labels[j] != labels[i]:
                overlap.update((i, j))
        active.append(i)
    rows, anchors = [], defaultdict(list)
    for i, ((a, b), speaker, similarities, sig) in enumerate(zip(spans, labels, scores, signatures)):
        by_id = dict(zip(ids, map(float, similarities)))
        assigned = by_id[speaker]
        rival = max((v for k, v in by_id.items() if k != speaker), default=None)
        reasons = []
        if rival is None:
            reasons.append('only one measured voice')
        elif assigned < SIMILARITY or assigned-rival < MARGIN:
            reasons.append('weak or close voice model scores')
        if b-a < max(1.5, minimum):
            reasons.append('shorter than the model reference turns')
        if i in overlap:
            reasons.append('turns overlap')
        if any(a < y and b > x for x,y in word_overlaps):
            reasons.append('recognized word times overlap')
        if sig is None:
            reasons.append('too little stable voiced audio')
        if not reasons:
            anchors[speaker].append(i)
        rows.append(dict(start=a, end=b, id=speaker, sure=False, reasons=reasons,
                         similarity=round(assigned, 3), runner_up=round(rival, 3) if rival is not None else None,
                         pitch_hz=sig[0] if sig else None))
    # Bound the reference work on long recordings. Exclude the query itself even in a small cluster.
    refs = {key: [values[j] for j in np.linspace(0, len(values)-1, min(25, len(values)), dtype=int)]
            for key, values in anchors.items()}
    for i, (row, sig) in enumerate(zip(rows, signatures)):
        if sig is None or len(ids) < 2:
            continue
        centres = {}
        for key in ids:
            ref = [signatures[j] for j in refs.get(key, []) if j != i]
            if len(ref) < 2:
                break
            centres[key] = np.median(ref, axis=0)
        if len(centres) != len(ids):
            row['reasons'].append('fewer than two other reference turns for each voice')
            continue
        vote, row['distances'] = acoustic_vote(sig, centres)
        if vote is None:
            row['reasons'].append('pitch or spectrum does not distinguish the voices')
        else:
            row['acoustic_id'] = vote
            if vote != row['id']:
                row['reasons'].append('voice model and acoustic reference disagree')
        row['sure'] = not row['reasons']
    return rows
