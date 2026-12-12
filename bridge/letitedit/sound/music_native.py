r"""ACE-Step 1.5 with its planner on the native engine (audio.cpp, audiocpp.py): one take for music_gen.py.

    generate(out, spec, log=None) -> the take's report, shaped as music_gen_worker.py's reply ('file', 'sample_rate',
                                     'seed', 'run_s', 'load_s', ...) plus 'engine', 'backend', 'threads',
                                     'peak_ram_gb', 'peak_commit_gb', 'planner'
    ready() / ensure(feature)        the engine and the model's files: here? / fetched on first use
    MODEL, LICENCE                   what the take's sidecar names

The planner (the 5 Hz language model) writes the music's plan (audio codes) from the description, and the turbo
music model writes the sound from it; it keeps the description as given (use_cot_caption off) and plays no words
('[Instrumental]'). The tempo, key and time signature asked for are passed to it; what isn't given, it chooses. The
engine runs on this PC's processor unless the 'audiocpp_backend' setting names another (only 'cpu' is measured). The
take is brought to the peak asked for (peak_db), as the Python engine does.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import letitedit.core.audiocpp as audiocpp

import letitedit.core.hardware as hardware  # noqa: E402

PACKAGE = hardware.MUSIC_NATIVE
MODEL = ('ACE-Music/Ace-Step1.5 on audio.cpp ' + audiocpp.VERSION + ' (acestep-v15-turbo DiT + 5Hz LM 1.7B planner + '
         'Qwen3-Embedding-0.6B + VAE; one Q8_0 GGUF from audio-cpp/audio.cpp-gguf)')
LICENCE = ('MIT (ACE-Step 1.5 code and weights): https://github.com/ACE-Music/ACE-Step-1.5/blob/main/LICENSE, '
           'https://huggingface.co/ACE-Music/Ace-Step1.5; Qwen3-Embedding-0.6B Apache-2.0; engine audio.cpp '
           + audiocpp.LICENCE)
FEATURE = 'Making music on this PC'


def ready():
    return audiocpp.ready(PACKAGE)


def ensure(feature=FEATURE):
    return audiocpp.ensure(PACKAGE, feature)


def _args(out, spec):
    a = ['--task', 'gen', '--task-route', 'text2music', '--text', spec['caption'], '--lyrics', '[Instrumental]',
         '--duration-seconds', f"{float(spec['duration']):g}", '--seed', str(int(spec['seed'])),
         '--num-inference-steps', str(int(8 if spec.get('steps') is None else spec['steps'])),
         '--request-option', f"shift={float(3.0 if spec.get('shift') is None else spec['shift']):g}",
         '--request-option', 'use_cot_caption=false', '--out-format', 'float32', '--log', '--out', str(out)]
    # float32: the engine's takes run over full scale, and its default 16-bit WAV clips them flat (5 Dec: 143 flat
    # runs in one take); letitedit's own step below brings the unclipped take to its peak
    if spec.get('bpm'):
        a += ['--request-option', f"bpm={int(round(float(spec['bpm'])))}"]
    if spec.get('key'):
        a += ['--request-option', f"keyscale={spec['key']}"]
    if spec.get('time_signature'):
        a += ['--request-option', f"timesignature={spec['time_signature']}"]
    return a


def _true_peak(ff, path):
    """The file's true peak (ffmpeg's ebur128, 4x oversampled), linear; None when it can't be read."""
    import letitedit.sound.model_tools as model_tools
    r = subprocess.run([ff, '-hide_banner', '-nostats', '-i', str(path), '-af', 'ebur128=peak=true', '-f', 'null', '-'],
                       capture_output=True, text=True, creationflags=model_tools.NO_WINDOW)
    m = re.search(r'True peak:\s*Peak:\s*(-?[\d.]+) dBFS', r.stderr or '')
    return 10 ** (float(m.group(1)) / 20) if m else None


CLIP_RUN = 4     # this many equal samples in a row at full scale is a flat top: the take was clipped


def clipped_runs(y, channels=2, peak=None):
    """Flat tops in interleaved samples y: per channel, runs of CLIP_RUN or more equal samples at |x| >= 0.999 and at
    the take's own maximum (peak, default y's): a clip is flat at one ceiling. A graphics card's half precision
    repeats a rounded value a few samples on a slow peak, at any height: those aren't counted."""
    import numpy as np
    top = float(np.nanmax(np.abs(y))) if peak is None and y.size else float(peak or 0.0)
    n = 0
    for c in range(channels):
        x = y[c::channels]
        if x.size < CLIP_RUN:
            continue
        a = np.abs(x[1:])
        flat = (a >= 0.999) & (a >= top * (1 - 1e-4)) & (np.abs(np.diff(x)) <= 1e-6)
        d = np.diff(np.concatenate(([0], flat.astype(np.int8), [0])))
        n += int(((np.flatnonzero(d == -1) - np.flatnonzero(d == 1)) >= CLIP_RUN - 1).sum())
    return n


def _peak_to(path, peak_db):
    """The take brought to peak_db, on its true peak as well as its samples (32-bit float WAV, same rate): the engine's
    takes run square near full scale, so between samples they reach 2-3 dB above the sample peak, where a phone's
    player crackles. Returns (sample rate, sample peak before in dBFS, flat-topped runs found: clipped_runs); a take
    with nothing in it (silence, not-a-number) is left as it is."""
    import numpy as np
    import letitedit.sound.model_tools as model_tools
    ff = model_tools._ffmpeg()
    probe = subprocess.run([ff, '-v', 'error', '-i', str(path), '-f', 'f32le', '-ac', '2', '-'], capture_output=True,
                           creationflags=model_tools.NO_WINDOW, check=True)
    y = np.frombuffer(probe.stdout, dtype=np.float32)
    peak = float(np.nanmax(np.abs(y))) if y.size else 0.0
    info = subprocess.run([ff, '-hide_banner', '-i', str(path)], capture_output=True, text=True,
                          creationflags=model_tools.NO_WINDOW)
    m = re.search(r'(\d+) Hz', info.stderr or '')
    rate = int(m.group(1)) if m else 48000
    if not (peak > 1e-3) or not np.isfinite(y).all():
        return rate, None, 0
    clips = clipped_runs(y, peak=peak)
    gain = 10 ** (float(peak_db) / 20) / max(peak, _true_peak(ff, path) or 0.0)
    tmp = Path(path).with_name(Path(path).stem + '.peak.wav')
    subprocess.run([ff, '-v', 'error', '-y', '-i', str(path), '-af', f'volume={gain:.6f}', '-c:a', 'pcm_f32le',
                    str(tmp)], creationflags=model_tools.NO_WINDOW, check=True)
    os.replace(tmp, path)
    return rate, round(20 * float(np.log10(peak)), 2), clips


def _timings(log_text):
    """What the engine's log says each stage took (best effort: the log's own words)."""
    out = {}
    for line in log_text.splitlines():
        m = re.search(r'(planner|lm|dit|diffusion|vae|decode|encode|load)[^\n]{0,40}?([0-9]+(?:\.[0-9]+)?)\s*(ms|s)\b',
                      line, re.I)
        if m:
            v = float(m.group(2)) / (1000.0 if m.group(3).lower() == 'ms' else 1.0)
            out.setdefault(m.group(1).lower(), round(v, 2))
    return out


def generate(out, spec, log=None, options=None):
    """One take of spec['duration'] seconds written to out (WAV), with the planner; options: the profile's
    (audiocpp.estimate), else the leanest."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    log = Path(log) if log else audiocpp.scratch() / 'music-last-run.log'   # the last run's, not one per take
    rep = audiocpp.run(PACKAGE, _args(out, spec), timeout=4 * 3600, log=log, options=options)
    if not out.is_file() or out.stat().st_size < 1000:
        raise audiocpp.RunFailed(f'audio.cpp finished but wrote no take: {rep["stdout_tail"][-400:].strip()}')
    rate, before, clips = _peak_to(out, spec.get('peak_db', -1.0))
    text = log.read_text(encoding='utf-8', errors='replace') if log.exists() else ''
    return {'file': str(out), 'sample_rate': rate, 'seed': int(spec['seed']), 'load_s': None, 'run_s': rep['seconds'],
            'gpu_peak_mb': 0, 'way': None, 'engine': rep['engine'], 'backend': rep['backend'],
            'threads': rep['threads'], 'peak_ram_gb': rep['peak_ram_gb'], 'peak_commit_gb': rep['peak_commit_gb'],
            'planner': True, 'peak_before_dbfs': before, 'clipped_runs': clips, 'options': options,
            'stages_s': _timings(text), 'log': str(log)}


if __name__ == '__main__':          # python music_native.py '{"caption": ..., "duration": 30, "seed": 1}' out.wav
    import sys
    print(json.dumps(generate(sys.argv[2], json.loads(sys.argv[1])), indent=1))
