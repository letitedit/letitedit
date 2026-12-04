"""YIN pitch on the 16 kHz speech grid used by timing and speaker analysis."""
import numpy as np

SR16 = 16000
HOP = .01


def yin(x16, n, floor, ceiling, thr=0.15):
    """YIN (cumulative mean normalised difference) on the 10 ms grid, vectorised with FFTs."""
    W = int(0.025 * SR16)
    tmax = min(int(SR16 / floor) + 1, 2 * W)
    tmin = max(2, int(SR16 / ceiling))
    pad = np.concatenate([np.zeros(W // 2), x16, np.zeros(W + tmax + SR16 // 10)])
    f0 = np.full(n, np.nan)
    hop = int(HOP * SR16)
    L = W + tmax
    m = 1 << int(np.ceil(np.log2(L + W)))
    for b0 in range(0, n, 1500):
        ks = np.arange(b0, min(n, b0 + 1500))
        segs = np.stack([pad[k * hop:k * hop + L] for k in ks])
        if not segs.size:
            continue
        a = segs[:, :W]
        r = np.fft.irfft(np.fft.rfft(segs, m, axis=1) * np.conj(np.fft.rfft(a, m, axis=1)), m, axis=1)[:, :tmax]
        cs = np.cumsum(np.concatenate([np.zeros((len(ks), 1)), segs ** 2], axis=1), axis=1)
        e1 = cs[:, W:W + 1] - cs[:, 0:1]
        e2 = cs[:, W:W + tmax] - cs[:, 0:tmax]
        d = np.maximum(e1 + e2 - 2 * r, 0.0)
        d[:, 0] = 0.0
        cm = np.cumsum(d[:, 1:], axis=1)
        dn = np.ones_like(d)
        dn[:, 1:] = d[:, 1:] * np.arange(1, tmax) / np.maximum(cm, 1e-12)
        for j, k in enumerate(ks):
            row = dn[j]
            below = np.flatnonzero(row[tmin:] < thr)
            if not below.size:
                continue
            t = tmin + below[0]
            while t + 1 < tmax and row[t + 1] < row[t]:
                t += 1
            if 1 <= t < tmax - 1:
                a_, b_, c_ = row[t - 1], row[t], row[t + 1]
                den = a_ - 2 * b_ + c_
                t = t + (0.5 * (a_ - c_) / den if abs(den) > 1e-12 else 0.0)
            if e1[j, 0] > 1e-7:
                f0[k] = SR16 / t
    f0[(f0 < floor) | (f0 > ceiling)] = np.nan
    return f0


def praat(x16, n, floor, ceiling):
    import parselmouth
    snd = parselmouth.Sound(x16, sampling_frequency=SR16)
    p = snd.to_pitch_ac(time_step=HOP, pitch_floor=float(floor), pitch_ceiling=float(ceiling))
    freq = p.selected_array['frequency']
    xs = np.asarray(p.xs())
    f0 = np.full(n, np.nan)
    if len(xs):
        idx = np.round((np.arange(n) * HOP - xs[0]) / HOP).astype(int)
        ok = (idx >= 0) & (idx < len(freq))
        f0[ok] = freq[idx[ok]]
    f0[~(f0 > 0)] = np.nan
    return f0
