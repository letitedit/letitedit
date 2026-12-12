r"""Generated instrumental music on this PC (ACE-Step 1.5, MIT), lined up with a cut by the beat tools.

    make(description, length=None, bpm=None, key=None, time_signature=None, seed=None, steps=None, shift=None,
         extra_s=None, hits=None, cuts=None, cuts_on=None, project=None, fit=None, land=None, crossfade_s=None,
         stretch_max=None, tolerance_s=None, snap=None, fade_in=None, fade_out=None, peak_db=None, out=None)
        -> {'file', 'raw_file', 'length_s', 'bpm', 'beats', 'downbeats', 'sections', 'fit', 'alignment', ...}
    release()   the music model off the GPU (model_tools.release() does the same for every model)

From a shell: python music_gen.py make '{"description": "...", "length": 30}'  -> the result as JSON.

Two engines (engine(): hardware.check()['music'], the 'music_engine' setting):
  'native'  ACE-Step with its planner on audio.cpp (music_native.py, audiocpp.py): any PC with the memory, on its
            processor; its files (about 5.8 GB) come on first use. One take is one run of the engine, under the PC
            render lock (one heavy job at a time); its memory is checked before it starts (audiocpp.gate).
  'python'  the music model without the planner in music_gen_worker.py in C:\LetItEdit\envs\music_acestep (one of
            model_tools' workers: same GPU lock, same make-room rule, exits after LETITEDIT_MODEL_IDLE seconds idle),
            on PCs that already have it and the NVIDIA card and RAM it was measured to need.
The Python engine: How the models are held follows the card
(model_tools.MUSIC_WAYS): on one of 8 GB or less, or when too little of a bigger one is free, they wait in RAM between
their steps. The model often ends a piece before the time it was asked for and leaves silence after it: that silence is
left out, and a take whose music is shorter than the length asked for is written again longer. The take is analysed
with perception.music (tempo, beats, downbeats, sections) and, when a length or hits are given, cut and joined on its
own beats and bars by av_tools.fit_music (letitedit_fit_music).
"""
from __future__ import annotations
import letitedit.core.quiet_subprocess as quiet_subprocess  # noqa: F401  (T52: no console windows, so nothing takes the keyboard focus)

import hashlib
import json
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

from letitedit.core import paths as _paths  # noqa: E402  (the install folder and bridge\, wherever this file is)
HERE = _paths.BRIDGE
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import letitedit.sound.model_tools as model_tools  # noqa: E402

MODEL = 'ACE-Music/Ace-Step1.5 (acestep-v15-turbo 2B DiT + VAE + Qwen3-Embedding-0.6B; DiT-only, no 5 Hz LM)'
LICENCE = ('MIT (code and weights): https://github.com/ACE-Music/ACE-Step-1.5/blob/main/LICENSE, '
           'https://huggingface.co/ACE-Music/Ace-Step1.5')
MUSIC_PYTHON = model_tools.MUSIC_PYTHON
CACHE = model_tools.CACHE.parent / 'music_gen'
DEFAULTS = {'steps': 8, 'shift': 3.0, 'extra_s': 8.0, 'length': 30.0, 'cuts_on': 'downbeat', 'peak_db': -1.0,
            'min_s': 10.0, 'max_s': 600.0}
NEED_MB = model_tools.MUSIC_WAYS['card']['need_mb']     # with every model on the card; _size has the other ways
# a take's ending: the music is over where the sound stays this far under the take's peak to the file's end (the
# model's silence sits another 15 dB lower); RING_S more is kept after it
SILENT_DB, RING_S = -50.0, 0.1
MORE_S, MORE_TAKES = 4.0, 2      # a take that ended early is written again this much longer than it fell short, at most twice

if 'music' not in model_tools._WORKERS:
    model_tools._WORKERS['music'] = model_tools._Worker('music', MUSIC_PYTHON, HERE / 'music_gen_worker.py')
model_tools.NEED_MB[('music', 'generate')] = NEED_MB


def _way(total, free, loaded=None):
    """How the models are held on a card of total MB with free MB of it free: the fastest way that fits, else the one
    that needs least. loaded: the way they are held already, kept while it fits (another one means loading again)."""
    ways = [w for w, v in model_tools.MUSIC_WAYS.items() if v['need_mb'] is not None]
    off = [w for w in ways if w != 'card']
    ways = off if off and (total is None or total <= model_tools.MUSIC_OFFLOAD_CARD_MB) else ways
    if free is None:
        return loaded if loaded in ways else ways[0]
    fit = [w for w in ways if free >= model_tools.MUSIC_WAYS[w]['need_mb']]
    return loaded if loaded in fit else fit[0] if fit else ways[-1]


def _size(w, args):
    """model_tools.JOB_SIZE for the music model: (MB to make free on the GPU, the job's arguments with its way)."""
    loaded = getattr(w, 'way', None) if w.alive() else None
    if loaded and w.on_gpu:
        way, need = loaded, model_tools.MUSIC_WAYS[loaded]['warm_mb']
    else:
        import letitedit.core.hardware as hardware
        total = hardware.check().get('gpu_total_mb')
        free = model_tools._gpu_free_mb()
        want = model_tools.MUSIC_WAYS[_way(total, total, loaded)]['need_mb']       # the best this card could hold when empty
        if free is not None and total is not None and free < want:
            free = model_tools._free_own(want, keep=w, free=free)     # this process's other models make room first
        way = _way(total, free, loaded)
        need = model_tools.MUSIC_WAYS[way]['need_mb']
        if not (loaded and w.alive()):
            import letitedit.core.memory_room as memory_room
            memory_room.make_room(model_tools.MUSIC_WAYS[way].get('commit_gb') or 0, 'the music model')
    w.way = way
    return need, {**args, 'way': way}


model_tools.JOB_SIZE[('music', 'generate')] = _size


def _r(x, nd=3):
    return None if x is None else round(float(x), nd)


# the PC's memory, not the card's: Python's own error, torch's allocator for it, and Windows out of memory to promise
_PC_MEMORY = re.compile(r'\bMemoryError|DefaultCPUAllocator|bad_alloc|paging file|os error 1455|WinError 1455', re.I)


def _out_of_memory(error):
    return re.search(r'memory|vram', str(error), re.I) is not None


def _plain_memory_error(error):
    """The model's "Reduce batch size" advice names settings this tool doesn't have, and its figures round to the same
    number. When the graphics card is what's short, say that; anything else stays as it was."""
    if _PC_MEMORY.search(str(error)):
        return RuntimeError("there is not enough of the PC's own memory (RAM) free for the music model right now: it uses up "
                            'to 12 GB. The same call can be made again with other programs closed; a library song or a '
                            f'written score needs far less (the model said: {str(error)[:160]})')
    if not _out_of_memory(error):
        return error
    return RuntimeError('there is not enough free graphics memory for the music model right now: something else on this PC '
                        'is using the graphics card. The same call can be made again once that has finished, and a '
                        f'shorter length needs less (the model said: {str(error)[:160]})')


def _slug(text, n=40):
    s = re.sub(r'[^a-z0-9]+', '-', str(text).lower()).strip('-')
    return (s[:n].rstrip('-')) or 'music'


def _ffmpeg():
    return model_tools._ffmpeg()


def _tag(src, dst, title, comment, seconds=None):
    """Copy src to dst (same samples, its first `seconds` when given) with generated-media metadata; the codec follows
    dst's extension."""
    import letitedit.pictures.gen_common as gen_common
    ext = Path(dst).suffix.lower()
    codec = {'.wav': ['-c:a', 'copy'], '.flac': ['-c:a', 'flac'], '.mp3': ['-c:a', 'libmp3lame', '-b:a', '320k'],
             '.m4a': ['-c:a', 'aac', '-b:a', '256k'], '.ogg': ['-c:a', 'libvorbis', '-q:a', '8']}.get(ext, ['-c:a', 'copy'])
    tmp = Path(dst).with_name(Path(dst).stem + '.tmp' + ext)
    subprocess.run([_ffmpeg(), '-v', 'error', '-y', '-i', str(src), *(['-t', f'{seconds:.4f}'] if seconds else []),
                    '-map_metadata', '-1', *codec,
                    *gen_common.meta_args('music', title, comment), str(tmp)], check=True,
                   creationflags=model_tools.NO_WINDOW)
    os.replace(tmp, dst)


def _project_info(project):
    import letitedit.timeline.timeline_model as timeline_model
    tl = timeline_model.load(project)
    cuts = [round(f / tl.fps, 4) for f in tl.cut_points()]
    return {'project': str(Path(project).resolve()), 'length_s': round(tl.seconds, 3), 'fps': tl.fps, 'v1_cuts_s': cuts}


def _nearest(arr, t):
    return min(arr, key=lambda x: abs(x - t)) if arr else None


def release():
    """The music model off the GPU (and out of RAM)."""
    w = model_tools._WORKERS['music']
    with model_tools._gpu_turn():
        return {'music': bool(w.alive() and w.call('release', timeout=300).get('released'))}


def music_ends(path):
    """(seconds at which the music of a sound file ends, its length): the last moment above SILENT_DB under its peak,
    plus RING_S. 0 when nothing in it sounds."""
    import numpy as np
    import letitedit.sound.av_tools as av_tools
    rate = 16000
    y = np.abs(av_tools._decode(path, rate, 2))
    if not y.size:
        return 0.0, 0.0
    length, peak = len(y) / rate, float(y.max())
    if not peak > 1e-3:                        # -60 dBFS; also not a number: the model wrote nothing
        return 0.0, length
    loud = np.flatnonzero(y.max(axis=1) > peak * 10 ** (SILENT_DB / 20))
    return min(length, (int(loud[-1]) + 1) / rate + RING_S), length


def _raw_path(spec, description):
    h = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:10]
    return CACHE / 'takes' / f"generated-music-{_slug(description)}-{spec['seed']}-{h}.wav"


def _take(spec, description, length, fit, seed_fixed=False):
    """A take with at least `length` seconds of music: written again, longer, while the model ends its piece before
    that (MORE_TAKES times at most; the take with the most music is kept). A silent take is made once more with another
    seed (not when the seed was asked for), never longer. Returns {spec, cached, gen, raw, ends_s, raw_s, takes,
    silent_seeds when there were any}."""
    best, n, silent = None, 0, []
    while True:
        n += 1
        spec, asked = dict(spec), spec['duration']
        try:
            cached, gen, raw = _generate_take(spec, description, spec['seed'], asked, fit, _raw_path(spec, description))
        except RuntimeError as e:
            if best is None or not _out_of_memory(e):
                raise
            break                              # the longer one doesn't fit on the card: the take there is
        ends, raw_s = music_ends(raw)
        if ends < 1.0:
            # silence (or not-a-number) isn't an early ending: a longer take wouldn't help. Another seed once, unless
            # the seed was asked for; then say so plainly
            silent.append(spec['seed'])
            if len(silent) > 1 or seed_fixed or best is not None:
                break
            spec = {**spec, 'seed': random.randrange(2**31)}
            continue
        if best is None or ends > best['ends_s']:
            best = {'spec': spec, 'cached': cached, 'gen': gen, 'raw': raw, 'ends_s': ends, 'raw_s': raw_s}
        best['takes'] = n
        longer = min(DEFAULTS['max_s'], round(asked + (length - ends) + MORE_S, 3))
        # a shorter take than asked means a longer one doesn't fit on the card: the fit repeats this one on its bars
        # on the native engine a take is minutes of the processor: the fit loops a short one on its bars instead
        most = 0 if spec.get('engine') == 'native' else MORE_TAKES
        if ends >= length or n - len(silent) > most or longer <= asked or spec['duration'] < asked:
            break
        spec = {**spec, 'duration': longer}
    if best is None:
        why = ('twice in a row, so the music model may not run properly on this PC (a graphics card without half '
               'precision does this); a library song or a written score works on every PC' if len(silent) > 1 else
               'that can happen with one seed; another seed or description gives another take')
        raise RuntimeError(f"the music model wrote silence (seed {', '.join(map(str, silent))}): {why}")
    if silent:
        best['silent_seeds'] = silent
    return best


def _generate_take(spec, description, seed, gen_s, fit, raw):
    """The raw take: reused when cached, else written by the model (a 60 s take when a longer one runs out of
    graphics memory and the fit can loop it), tagged, with its sidecar."""
    cached = raw.exists() and raw.with_suffix('.wav.json').exists()
    gen = None
    if cached:
        gen = json.loads(raw.with_suffix('.wav.json').read_text(encoding='utf-8-sig')).get('generation')
    else:
        tmp = raw.with_name(raw.stem + '.model.wav')
        try:
            gen = _run(tmp, spec)
        except Exception as e:  # noqa: BLE001
            if spec.get('engine') == 'native':
                tmp.unlink(missing_ok=True)    # a half-written take is not kept
                raise                          # its own plain words (audiocpp.NotEnoughMemory, RunFailed)
            # Long takes can exceed the GPU's memory even with offloading. Write a 60 s take instead and let the
            # fit below loop it on its own bars to the length asked for (what an editor would do by hand).
            if not _out_of_memory(e) or not fit or spec['duration'] <= 60:
                raise _plain_memory_error(e) from e
            spec['duration'] = 60.0
            raw = _raw_path(spec, description)
            tmp = raw.with_name(raw.stem + '.model.wav')
            try:
                gen = _run(tmp, spec)
            except Exception as again:  # noqa: BLE001
                raise _plain_memory_error(again) from again
            gen = {**(gen or {}), 'note': f'a {gen_s:.0f} s take ran out of GPU memory; made 60 s and looped it on bars'}
        _tag(tmp, raw, description[:120], f'ACE-Step 1.5 turbo, seed {seed}; {description}')
        tmp.unlink(missing_ok=True)
        model, licence = _model(spec.get('engine') == 'native')
        raw.with_suffix('.wav.json').write_text(json.dumps({'generated': True, 'kind': 'music', 'spec': spec,
                                                            'model': model, 'licence': licence, 'generation': gen},
                                                           indent=1), encoding='utf-8')
    return cached, gen, raw


def _model(native):
    """(model, licence) as the take's sidecar names them."""
    if native:
        import letitedit.sound.music_native as music_native
        return music_native.MODEL, music_native.LICENCE
    return MODEL, LICENCE


def engine():
    """'native' (ACE-Step with its planner on audio.cpp) or 'python' (the GPU worker, without the planner): the
    hardware reading's choice (hardware._music, the 'music_engine' setting). Neither (the setting asks for the Python
    engine and it doesn't fit here): a plain RuntimeError, never the other engine instead."""
    import letitedit.core.hardware as hardware
    m = hardware.check()['music']
    e = m.get('engine')
    if e in ('ace-step', 'ace-step-native'):
        return 'python' if e == 'ace-step' else 'native'
    raise RuntimeError('music is not made on this PC: ' + str(m.get('why') or 'no engine fits')
                       + '; a library song (letitedit_soundtrack) or a written score (letitedit_music_write) works here')


def _run(out, spec):
    """One take by the model (spec['engine'] 'native': audio.cpp, after its memory check; else the Python worker).
    Which way the worker's models were held in the end is kept for the next one's size (_size)."""
    if spec.get('engine') == 'native':
        import letitedit.core.render_lock as render_lock
        import letitedit.core.audiocpp as audiocpp
        import letitedit.sound.music_native as music_native
        music_native.ensure()
        with render_lock.model_slot('music make'):
            est = audiocpp.gate(music_native.PACKAGE, float(spec['duration']), 'Making music on this PC')
            if est.get('warning'):
                import letitedit.core.first_use as first_use
                first_use.say_in_reply('Music: ' + est['warning'])
            return {**music_native.generate(out, spec, options=est['options']), 'estimate': est}
    gen = model_tools._job('music', 'generate', timeout=3600, out=str(out), **spec)
    model_tools._WORKERS['music'].way = gen.get('way') or getattr(model_tools._WORKERS['music'], 'way', None)
    return gen


def _cut_alignment(cuts, proj, beats, downs):
    """Per cut, the nearest beat and downbeat of the music and how far each is from the cut."""
    alignment = []
    for c in cuts or (proj['v1_cuts_s'] if proj else []):
        b, d = _nearest(beats, c), _nearest(downs, c)
        alignment.append({'cut_s': _r(c), 'nearest_beat_s': _r(b), 'beat_offset_s': _r(None if b is None else b - c),
                          'nearest_downbeat_s': _r(d),
                          'downbeat_offset_s': _r(None if d is None else d - c)})
    return alignment


def make(description, length=None, bpm=None, key=None, time_signature=None, seed=None, steps=None, shift=None,
         extra_s=None, hits=None, cuts=None, cuts_on=None, project=None, fit=None, land=None, crossfade_s=None,
         stretch_max=None, tolerance_s=None, snap=None, fade_in=None, fade_out=None, peak_db=None, out=None):
    """Instrumental music written by a local model to a text description, then cut to a length or to hit times.

    description: what the music is (genre, instruments, mood, energy, era...; the model's caption, < 512 characters).
    length: seconds wanted (default: the project's length with project=, else 30). bpm (30-300), key ('C major',
    'F# minor', ...), time_signature (2, 3, 4 or 6): passed to the model; None = the model's own choice.
    seed: repeatable take (None: random, reported). steps (default 8), shift (default 3.0): the turbo model's
    diffusion steps and timestep shift. peak_db: the take's peak level (default -1.0 dBFS).
    The take is generated extra_s seconds (default 8) longer than length (10-600 s), so the fit has bars to cut on; the
    silence the model leaves after its ending is not used, and a take with less music than length is written again
    longer (settings.takes, generated_s, take_music_s).
    fit: cut and join the take on its own beats and bars with av_tools.fit_music (default True when there is a length
    or hits): length, hits ([[output_s, 'downbeat' | 'beat' | 'section' | 'section:<name>' | 'end' | take_s], ...]),
    land, crossfade_s, stretch_max, tolerance_s, snap, fade_in, fade_out pass through (their defaults are fit_music's).
    cuts: times (s) in the output, or 'project' (the project's V1 cut times); cuts_on 'downbeat' (default) | 'beat' |
    'section' turns each into a hit, 'none' only reports where the music's grid falls at each cut.
    project: a .mlt project: its length is the default length, its V1 cuts are reported, and files go to
    <project folder>\\made (else C:\\LetItEdit\\cache\\music_gen). out: the output file (.wav 32-bit float, .flac,
    .mp3, .m4a, .ogg).
    Returns the file (fitted to length, or with fit=False the take up to its own ending), the raw take, tempo asked and measured, beats,
    downbeats and sections of the file, the fit report (pieces, joints, hits), per cut the nearest beat and downbeat
    and their distance, the model, licence, every setting used, timings and GPU use. Every file is named
    'generated-music-...' with metadata (title 'Generated music: ...', comment 'generated by letitedit - not camera
    footage; ...', letitedit_ai_generated=1) and a sidecar <file>.json.
    """
    import letitedit.sound.av_tools as av_tools
    import letitedit.footage.perception as perception
    t0 = time.monotonic()
    description = ' '.join(str(description or '').split())
    if not description:
        raise ValueError('description is empty')
    if len(description) > 512:
        raise ValueError(f'description is {len(description)} characters; the model reads up to 512')
    proj = _project_info(project) if project else None
    if cuts == 'project':
        if not proj:
            raise ValueError("cuts='project' needs project=")
        cuts = proj['v1_cuts_s']
    cuts = [float(c) for c in (cuts or [])]
    cuts_on = (cuts_on or DEFAULTS['cuts_on']).lower()
    if cuts_on not in ('downbeat', 'beat', 'section', 'none'):
        raise ValueError("cuts_on: 'downbeat', 'beat', 'section' or 'none'")
    hits = [list(h) for h in (hits or [])]
    # a hard hit on a picture cut lands half a frame early so it reads as on the cut [AOTC Dune]
    early = 0.5 / float(proj['fps']) if proj and proj.get('fps') else 0.5 / 30.0
    if cuts and cuts_on != 'none':
        hits += [[round(c - early, 4), cuts_on] for c in cuts]
    length_given = length is not None
    length = float(length) if length is not None else (proj['length_s'] if proj else DEFAULTS['length'])
    fit = (length_given or bool(proj) or bool(hits)) if fit is None else bool(fit)
    steps = int(DEFAULTS['steps'] if steps is None else steps)
    shift = float(DEFAULTS['shift'] if shift is None else shift)
    extra = float(DEFAULTS['extra_s'] if extra_s is None else extra_s)
    peak = float(DEFAULTS['peak_db'] if peak_db is None else peak_db)
    seed_fixed = seed is not None
    seed = random.randrange(2**31) if seed is None else int(seed)
    if bpm is not None and not 30 <= float(bpm) <= 300:
        raise ValueError('bpm: 30-300')
    if time_signature is not None and str(time_signature).split('/')[0] not in ('2', '3', '4', '6'):
        raise ValueError('time_signature: 2, 3, 4 or 6')
    ts = str(time_signature).split('/')[0] if time_signature is not None else ''
    gen_s = min(DEFAULTS['max_s'], max(DEFAULTS['min_s'], length + extra))

    folder = Path(proj['project']).parent / 'made' if proj else CACHE
    folder.mkdir(parents=True, exist_ok=True)
    spec = {'caption': description, 'duration': round(gen_s, 3), 'bpm': bpm, 'key': key or '', 'time_signature': ts,
            'seed': seed, 'steps': steps, 'shift': shift, 'peak_db': peak}
    native = engine() == 'native'
    if native:                          # another engine writes another piece: its takes are cached apart
        spec['engine'] = 'native'
    model, licence = _model(native)
    _raw_path(spec, description).parent.mkdir(parents=True, exist_ok=True)
    t = _take(spec, description, length, fit, seed_fixed)
    spec, cached, gen, raw, take_s = t['spec'], t['cached'], t['gen'], t['raw'], t['ends_s']
    seed = spec['seed']                 # another one when the first seed's take was silent
    t_gen = time.monotonic()
    song = raw                          # the take without the silence after its ending
    if t['raw_s'] - take_s > 0.05:
        song = raw.with_name(raw.stem + '.music.wav')
        if not song.exists():
            _tag(raw, song, description[:120], f'ACE-Step 1.5 turbo, seed {seed}; {description}', seconds=take_s)
    take = perception.music(str(song))

    fit_rep = None
    if fit:
        name = Path(out).name if out else f'generated-music-{_slug(description)}-{seed}-{_r(length, 2):g}s.wav'
        dst = Path(out) if out else folder / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp_fit = dst.with_name(dst.stem + '.fit.wav')
        # a take shorter than the length asked for repeats its middle (on bars) until it is long enough
        loop = [min(8.0, take_s * 0.15), take_s * 0.85] if length > take_s else None
        fit_rep = av_tools.fit_music(str(song), length=length, hits=hits or None, out=str(tmp_fit), land=land,
                                     crossfade_s=crossfade_s, stretch_max=stretch_max, tolerance_s=tolerance_s,
                                     snap=snap, fade_in=fade_in, fade_out=fade_out, loop=loop)
        _tag(tmp_fit, dst, description[:120], f'ACE-Step 1.5 turbo, seed {seed}, fitted to {length:g} s on its beats')
        tmp_fit.unlink(missing_ok=True)
        fit_rep['file'] = str(dst)
        grid = fit_rep['grid']
        beats, downs, secs = grid['beats'], grid['downbeats'], grid['sections']
        final = dst
        final_len = fit_rep['length_s']
    else:
        if out:
            final = Path(out)
            final.parent.mkdir(parents=True, exist_ok=True)
            _tag(song, final, description[:120], f'ACE-Step 1.5 turbo, seed {seed}; {description}')
        else:
            final = song
        beats, downs = take.get('beat_times') or [], take.get('downbeats') or []
        secs = [[_r(s[0]), s[2]] for s in take.get('sections') or []]
        final_len = take.get('duration') or take_s

    alignment = _cut_alignment(cuts, proj, beats, downs)
    result = {
        'file': str(final), 'raw_file': str(raw), 'length_s': _r(final_len), 'raw_length_s': _r(t['raw_s']),
        'bpm_asked': bpm, 'bpm': take.get('bpm'), 'pulse': take.get('pulse'),
        'beats': [_r(t) for t in beats], 'downbeats': [_r(t) for t in downs], 'sections': secs,
        'raw_sections': [[_r(s[0]), _r(s[1]), s[2]] for s in take.get('sections') or []],
        'fit': None if fit_rep is None else {k: fit_rep[k] for k in ('length_s', 'settings', 'pieces', 'joints',
                                                                     'hits', 'music_ends_s', 'peak', 'snapped')},
        'alignment': alignment, 'project': proj, 'description': description,
        'settings': {'length': length, 'bpm': bpm, 'key': key, 'time_signature': ts or None, 'seed': seed,
                     'steps': steps, 'shift': shift, 'extra_s': extra, 'generated_s': spec['duration'],
                     'take_music_s': _r(take_s), 'takes': t['takes'],
                     'peak_db': peak, 'fit': fit, 'cuts_on': cuts_on, 'cut_hits_early_s': round(early, 4),
                     'instrumental': True, 'lm': native, 'engine': 'native' if native else 'python'},
        'model': model, 'licence': licence, 'sample_rate': (gen or {}).get('sample_rate'), 'cached': cached,
        'timings': {'generate_s': None if cached else (gen or {}).get('run_s'),
                    'model_load_s': None if cached else (gen or {}).get('load_s'),
                    'analyse_and_fit_s': round(time.monotonic() - t_gen, 2),
                    'took_s': round(time.monotonic() - t0, 2)},
        'gpu_peak_mb': (gen or {}).get('gpu_peak_mb'), 'gpu': None if cached else (gen or {}).get('gpu'),
        'generated': True,
    }
    if native and not cached:
        result['memory'] = {k: gen.get(k) for k in ('peak_ram_gb', 'peak_commit_gb', 'backend', 'threads', 'engine')}
        if (gen.get('estimate') or {}).get('warning'):
            result['warning'] = gen['estimate']['warning']
        result['clipped_runs'] = gen.get('clipped_runs')
        if gen.get('clipped_runs'):
            result['warning'] = (result.get('warning', '') + '; ' if result.get('warning') else '') + (
                f"the engine clipped this take ({gen['clipped_runs']} flat tops): it may crackle; another seed is "
                'another take')
    if t.get('silent_seeds'):
        result['silent_seeds'] = t['silent_seeds']
    heard = final_len if fit_rep is None else min(final_len, fit_rep.get('music_ends_s') or final_len)
    if heard < length - 0.25:
        result['short_by_s'] = _r(length - heard)
    if final != raw:
        Path(str(final) + '.json').write_text(json.dumps({'generated': True, 'kind': 'music', 'spec': spec,
                                                          'model': model, 'licence': licence,
                                                          'result': {k: v for k, v in result.items()
                                                                     if k not in ('beats',)}},
                                                         indent=1, default=str), encoding='utf-8')
    return result


def _main(argv):
    if len(argv) < 2 or argv[1] not in ('make', 'release'):
        print('usage: python music_gen.py make|release \'{"description": "...", ...}\'', file=sys.stderr)
        return 2
    args = json.loads(argv[2]) if len(argv) > 2 and argv[2].strip() else {}
    print(json.dumps(globals()[argv[1]](**args), indent=1, default=str))
    return 0


if __name__ == '__main__':
    sys.exit(_main(sys.argv))
