"""The engine's three leak checks on Linux: chain_ref, cache_ref and resample_ref (engine-patches/mlt-chain-normalizer-ref,
mlt-cache-held-item, mlt-resample-close), the same steps as their Windows scripts, measured the Linux way.

    python3 check_refs_linux.py --app <app folder> [--media <video>] [--json]

On Windows each MLT property owns an event, so a leaked object shows as handles. On Linux it doesn't: a leaked link,
filter or clip shows as heap memory still in use (glibc's mallinfo2), a leaked decoder as threads (/proc/self/task) and
often an open file (/proc/self/fd). Each probe runs in a child process with only the app's engine loaded (its lib/ on
the library path, its modules), repeats the case and its comparison, and reads all three counts after each cycle.

  chain_ref     a clip (chain + source) with the normalizer links vs one without, closed after three frames, 5 times:
                the clip with links may keep no more than the one without (heap within 64 KB, files and threads 0
                per clip).
  cache_ref     with the decoder cache at 4: a clip keeps a frame, six other clips open and close (pushing its decoder
                out), it draws again, closes, the frame is released; 5 times, vs the same without the eviction: the
                threads come back (within 2 at the end) and no file stays open.
  resample_ref  a resample filter attached to a colour producer, both closed, 8 times, vs a channelcopy filter; and a
                clip made through the loader (color:black): no more heap than the comparison (within 2 KB a cycle; the
                unpatched filter keeps about 5 KB a cycle, the patched one none).

Exit 0 when all pass, 1 when one fails, 2 when a probe can't run. No renders; seconds each.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

V = ctypes.c_void_p


class Mallinfo2(ctypes.Structure):
    _fields_ = [(n, ctypes.c_size_t) for n in ('arena', 'ordblks', 'smblks', 'hblks', 'hblkhd', 'usmblks', 'fsmblks',
                                               'uordblks', 'fordblks', 'keepcost')]


def counts():
    libc = ctypes.CDLL(None)
    libc.mallinfo2.restype = Mallinfo2
    m = libc.mallinfo2()
    return {'heap': int(m.uordblks + m.hblkhd), 'files': len(os.listdir('/proc/self/fd')),
            'threads': len(os.listdir('/proc/self/task'))}


def engine(app):
    mlt = ctypes.CDLL(str(Path(app) / 'lib' / 'libmlt-7.so.7'), mode=ctypes.RTLD_GLOBAL)
    for name, res, args in [
            ('mlt_factory_init', V, [ctypes.c_char_p]), ('mlt_profile_init', V, [ctypes.c_char_p]),
            ('mlt_factory_producer', V, [V, ctypes.c_char_p, V]), ('mlt_factory_filter', V, [V, ctypes.c_char_p, V]),
            ('mlt_chain_init', V, [V]), ('mlt_chain_set_source', None, [V, V]),
            ('mlt_chain_attach_normalizers', None, [V]), ('mlt_chain_link_count', ctypes.c_int, [V]),
            ('mlt_chain_close', None, [V]), ('mlt_producer_close', None, [V]), ('mlt_filter_close', None, [V]),
            ('mlt_producer_attach', ctypes.c_int, [V, V]),
            ('mlt_service_get_frame', ctypes.c_int, [V, ctypes.POINTER(V), ctypes.c_int]),
            ('mlt_frame_get_image', ctypes.c_int, [V, ctypes.POINTER(V), ctypes.POINTER(ctypes.c_int),
                                                   ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int),
                                                   ctypes.c_int]),
            ('mlt_frame_get_audio', ctypes.c_int, [V, ctypes.POINTER(V), ctypes.POINTER(ctypes.c_int),
                                                   ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int),
                                                   ctypes.POINTER(ctypes.c_int)]),
            ('mlt_frame_close', None, [V]), ('mlt_producer_seek', ctypes.c_int, [V, ctypes.c_int]),
            ('mlt_service_cache_set_size', None, [V, ctypes.c_char_p, ctypes.c_int])]:
        f = getattr(mlt, name)
        f.restype, f.argtypes = res, args
    mlt.mlt_factory_init(os.environ['MLT_REPOSITORY'].encode())
    if os.environ.get('CHECK_REFS_MLT_DEBUG'):          # (diagnosis) the engine's own log, to stderr
        mlt.mlt_log_set_level.argtypes = [ctypes.c_int]
        mlt.mlt_log_set_level(48)
    return mlt, mlt.mlt_profile_init(None)


def draw(mlt, service, position=None, audio=False):
    """One frame of service (an image, or its sound); returns the frame (the caller closes it)."""
    if position is not None:
        mlt.mlt_producer_seek(service, position)
    frame, img = V(), V()
    mlt.mlt_service_get_frame(service, ctypes.byref(frame), 0)
    if audio:
        fmt, freq, ch, n = ctypes.c_int(1), ctypes.c_int(48000), ctypes.c_int(2), ctypes.c_int(1601)
        mlt.mlt_frame_get_audio(frame, ctypes.byref(img), ctypes.byref(fmt), ctypes.byref(freq), ctypes.byref(ch),
                                ctypes.byref(n))
    else:
        fmt, w, h = ctypes.c_int(1), ctypes.c_int(320), ctypes.c_int(180)
        mlt.mlt_frame_get_image(frame, ctypes.byref(img), ctypes.byref(fmt), ctypes.byref(w), ctypes.byref(h), 0)
    return frame


def probe_chain(app, media, variant, cycles=5):
    mlt, profile = engine(app)
    rows, links = [], 0
    for _ in range(cycles):
        src = mlt.mlt_factory_producer(profile, b'avformat-novalidate', str(media).encode())
        if not src:
            raise SystemExit(f'the engine could not open {media}')
        chain = mlt.mlt_chain_init(profile)
        mlt.mlt_chain_set_source(chain, src)
        mlt.mlt_producer_close(src)
        if variant == 'normalized':
            mlt.mlt_chain_attach_normalizers(chain)
        links = mlt.mlt_chain_link_count(chain)
        for i in range(3):
            mlt.mlt_frame_close(draw(mlt, chain, 30 + i * 10))
        mlt.mlt_chain_close(chain)
        rows.append(counts())
    return {'variant': variant, 'links': links, 'after_close': rows}


def probe_cache(app, media, variant, cycles=5):
    mlt, profile = engine(app)
    mlt.mlt_service_cache_set_size(None, b'producer_avformat', 4)
    start = counts()
    for _ in range(cycles):
        clip = mlt.mlt_factory_producer(profile, b'avformat-novalidate', str(media).encode())
        if not clip:
            raise SystemExit(f'the engine could not open {media}')
        kept = draw(mlt, clip, 30)
        if variant in ('evicted', 'evicted-frame-first'):
            for other in [mlt.mlt_factory_producer(profile, b'avformat-novalidate', str(media).encode())
                          for _j in range(6)]:
                mlt.mlt_producer_close(other)
        mlt.mlt_frame_close(draw(mlt, clip, 0))
        if variant == 'evicted-frame-first':      # (diagnosis) the kept frame released while its clip is open
            mlt.mlt_frame_close(kept)
            mlt.mlt_producer_close(clip)
        else:
            mlt.mlt_producer_close(clip)
            mlt.mlt_frame_close(kept)
    for _ in range(20):                      # decoder threads end on their own a moment after their decoder
        import time
        time.sleep(0.1)
    return {'variant': variant, 'start': start, 'end': counts()}


def probe_resample(app, variant, cycles=8):
    mlt, profile = engine(app)
    rows = []
    for _ in range(cycles):
        if variant == 'loader':                     # as the XML loader makes every clip
            clip = mlt.mlt_factory_producer(profile, None, b'color:black')
        else:
            clip = mlt.mlt_factory_producer(profile, b'color', b'black')
            f = mlt.mlt_factory_filter(profile, variant.encode(), None)
            if not f:
                raise SystemExit(f'no {variant} filter')
            mlt.mlt_producer_attach(clip, f)
            mlt.mlt_filter_close(f)
        if not clip:
            raise SystemExit('the engine could not make a colour producer')
        mlt.mlt_producer_close(clip)
        rows.append(counts())
    return {'variant': variant, 'after_close': rows}


def child_env(app):
    app = Path(app)
    return dict(os.environ, LD_LIBRARY_PATH=str(app / 'lib'), MLT_REPOSITORY=str(app / 'lib' / 'mlt-7'),
                MLT_DATA=str(app / 'share' / 'mlt-7'), MLT_PROFILES_PATH=str(app / 'share' / 'mlt-7' / 'profiles'),
                QT_QPA_PLATFORM=os.environ.get('QT_QPA_PLATFORM', 'offscreen'))


def run_child(app, *args):
    r = subprocess.run([sys.executable, __file__, '--app', str(app), '--child', *args], env=child_env(app),
                       capture_output=True, text=True, timeout=180)
    line = [x for x in r.stdout.splitlines() if x.startswith('{')]
    if r.returncode or not line:
        raise RuntimeError(f'probe failed ({r.returncode}): {r.stdout[-300:]} {r.stderr[-400:]}')
    return json.loads(line[-1])


def per_cycle(rows, key):
    """Growth per cycle after the first (which fills the engine's own caches)."""
    return (rows[-1][key] - rows[1][key]) / max(1, len(rows) - 2)


def make_clip(app, folder):
    out = Path(folder) / 'refs-clip.mp4'
    r = subprocess.run([str(Path(app) / 'ffmpeg'), '-v', 'error', '-y', '-f', 'lavfi', '-i',
                        'testsrc2=size=640x360:rate=30:duration=3', '-f', 'lavfi', '-i',
                        'sine=frequency=440:sample_rate=48000:duration=3', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                        '-c:a', 'aac', '-shortest', str(out)], capture_output=True, text=True, timeout=120)
    if r.returncode or not out.exists():
        raise RuntimeError(f'could not make a test clip: {r.stderr[-300:]}')
    return out


def check(app, media):
    out = {}
    bare, norm = run_child(app, 'chain', 'bare', str(media)), run_child(app, 'chain', 'normalized', str(media))
    extra = {k: per_cycle(norm['after_close'], k) - per_cycle(bare['after_close'], k) for k in ('heap', 'files', 'threads')}
    out['chain_ref'] = {'links': norm['links'], 'extra_per_clip': extra,
                        'pass': norm['links'] > 0 and extra['heap'] <= 65536 and extra['files'] <= 0
                        and extra['threads'] <= 0}
    plain, evicted = run_child(app, 'cache', 'plain', str(media)), run_child(app, 'cache', 'evicted', str(media))
    kept = {v['variant']: {k: v['end'][k] - v['start'][k] for k in ('threads', 'files', 'heap')} for v in (plain, evicted)}
    out['cache_ref'] = {'kept': kept, 'pass': kept['evicted']['threads'] - kept['plain']['threads'] <= 2
                        and kept['evicted']['files'] - kept['plain']['files'] <= 0}
    rows = {v: run_child(app, 'resample', v) for v in ('channelcopy', 'resample', 'loader')}
    heap = {v: per_cycle(r['after_close'], 'heap') for v, r in rows.items()}
    out['resample_ref'] = {'heap_per_cycle': heap,
                           'pass': heap['resample'] - heap['channelcopy'] <= 2048
                           and heap['loader'] - heap['channelcopy'] <= 2048}
    out['pass'] = all(v['pass'] for v in out.values() if isinstance(v, dict))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--app', required=True)
    ap.add_argument('--media')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--child', nargs='+')
    a = ap.parse_args(argv)
    if a.child:
        kind, variant, *rest = a.child
        if kind == 'chain':
            r = probe_chain(a.app, rest[0], variant)
        elif kind == 'cache':
            r = probe_cache(a.app, rest[0], variant)
        else:
            r = probe_resample(a.app, variant)
        print(json.dumps(r), flush=True)
        return 0
    try:
        with tempfile.TemporaryDirectory(prefix='refs-') as tmp:
            media = Path(a.media) if a.media else make_clip(a.app, tmp)
            result = check(a.app, media)
    except Exception as e:  # noqa: BLE001
        print('could not run:', e)
        return 2
    if a.json:
        print(json.dumps(result, indent=1))
    else:
        for k in ('chain_ref', 'cache_ref', 'resample_ref'):
            print(k, 'PASS' if result[k]['pass'] else 'FAIL', json.dumps({x: y for x, y in result[k].items() if x != 'pass'}))
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    sys.exit(main())
