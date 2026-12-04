"""The `inspect` kind: what is in a finished video made elsewhere (CONTRACT.md, "inspect"). Local only, the source read only.

The words and the location tags are what a caller acts on: the words are read whole with the product's own reader, and a
sound track that can't be read through is an error, never an empty transcript. Everything else (app credits, end cards,
music, film and TV, rights) is advice: a check that can't tell says `could_not_check` with a reason, and never fails the job.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from letitedit.core import media, paths, render_lock
from letitedit.studio import delivery, files, location_check, media_privacy, state
from letitedit.studio.sketch_worker import check_file

RUN_FILE = 'inspect-run.json'
LOG_FILE = 'inspect-worker.log'      # the last reading's errors, in the private job folder only
CHECKS = ('watermarks', 'end_cards', 'music', 'film_tv', 'transcript', 'choices')
MAX_WORDS_S = 1200                  # longer than this and the words are left unread (the whole file is read in one go)
MAX_PICTURES_S = 300
MAX_PICTURE = 4096 * 2160
LEVEL_RATE = 48000
MONO_LOSS_DB = 15
LONG_WORDS = 'The words are read in videos up to twenty minutes long. This video is longer.'
NO_CREDIT = 'The sampled pictures did not establish an app credit.'
UNKNOWN_RIGHTS = 'The available evidence cannot establish the rights.'
XMP_UUID = bytes.fromhex('be7acfcb97a942e89c71999491e3afac')
META_LIMIT = 4 << 20                # location_check reads a metadata box this far
ENGLISH = ('en', 'eng', 'und', 'zxx', 'mul', '')


def unchecked(reason):
    return {'status': 'could_not_check', 'reason': reason}


def flags():
    return {'creationflags': delivery._flags()}


# ------------------------------------------------------------------ what the file is

def quick(cmd, **kw):
    """A short reading. Out of time is a plain error: the program's own would put the command, the file's path in it, in the
    result."""
    try:
        return subprocess.run(cmd, capture_output=True, timeout=60, **kw, **flags())
    except subprocess.TimeoutExpired:
        raise state.StudioError('timeout', 'The video took too long to read.') from None


def streams(path):
    run = quick([str(media.ffprobe()), '-v', 'error', '-threads', '2', '-show_streams', '-show_format', '-of', 'json',
                 str(path)], text=True, encoding='utf-8', errors='replace')
    return json.loads(run.stdout or '{}') if run.returncode == 0 else {}


def number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def sound_tracks(data):
    zero = number((data.get('format') or {}).get('start_time')) or 0
    return [dict(index=s['index'], codec=s.get('codec_name'), rate=number(s.get('sample_rate')),
                 duration=number(s.get('duration')), offset=round((number(s.get('start_time')) or 0) - zero, 3),
                 language=((s.get('tags') or {}).get('language') or '').lower().split('-')[0])
            for s in data.get('streams') or [] if s.get('codec_type') == 'audio']


def picture_decodes(path):
    """One frame, whatever the decoder grumbles about on the way (a trimmed phone video often starts on a broken reference)."""
    run = quick([str(media.ffmpeg()), '-v', 'error', '-nostdin', '-threads', '2', '-i', str(path), '-map', '0:V:0',
                 '-frames:v', '1', '-vf', 'scale=16:16,format=gray', '-f', 'rawvideo', '-'])
    return len(run.stdout) == 256


def audio_level(path, track):
    """'silent', 'audible' or 'long' (past MAX_WORDS_S, whatever length the file states), from a decode of the whole track;
    StudioError when it doesn't decode to its stated end."""
    cmd = [str(media.ffmpeg()), '-v', 'info', '-nostats', '-hide_banner', '-nostdin', '-xerror', '-threads', '2', '-i',
           str(path), '-map', f'0:{track["index"]}', '-vn', '-sn', '-dn', '-t', str(MAX_WORDS_S + 2), '-af',
           f'aformat=sample_fmts=flt:sample_rates={LEVEL_RATE},astats=measure_perchannel=none:'
           'measure_overall=Peak_level+Number_of_samples', '-f', 'null', '-']
    try:
        run = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180, **flags())
    except subprocess.TimeoutExpired as exc:
        raise state.StudioError('timeout', 'The sound track took too long to read.') from exc
    samples = re.findall(r'Number of samples:\s*([\d.]+)', run.stderr)
    peak = re.findall(r'Peak level dB:\s*(-inf|-?[\d.]+)', run.stderr)
    if run.returncode or not samples or not peak or float(samples[-1]) <= 0:
        raise state.StudioError('source_unreadable', 'The sound track could not be decoded to its end. Export the video again.')
    seconds = float(samples[-1]) / LEVEL_RATE
    if seconds > MAX_WORDS_S + 1:
        return 'long'
    track['seconds'] = seconds
    if track['duration'] and seconds + 0.5 < track['duration']:
        raise state.StudioError('source_unreadable', 'The sound track ends before its stated length. Export the video again.')
    return 'silent' if peak[-1] == '-inf' else 'audible'


def lost_in_mono(path, track):
    """The speech reader hears one channel made of all of them. True when they cancel there, or hardly reach it."""
    def rms(*mono):
        run = subprocess.run([str(media.ffmpeg()), '-v', 'info', '-nostats', '-hide_banner', '-nostdin', '-threads', '2', '-i',
                              str(path), '-map', f'0:{track["index"]}', '-vn', '-sn', '-dn', '-t', str(MAX_WORDS_S + 2), '-af',
                              ','.join([*mono, 'aformat=sample_fmts=flt', 'astats=measure_perchannel=none:measure_overall=RMS_level']),
                              '-f', 'null', '-'],
                             capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180, **flags())
        level = re.findall(r'RMS level dB:\s*(-inf|-?[\d.]+)', run.stderr)
        return float(level[-1]) if level else None
    try:
        whole, one = rms(), rms('aformat=channel_layouts=mono')
    except (OSError, subprocess.SubprocessError):
        return True
    return whole is None or one is None or one < whole - MONO_LOSS_DB


def unheard_sound(out, tracks):
    """Why the sound reader's answer doesn't cover all of the file's sound, or ''. After sound_level."""
    readable = [t for t in tracks if t['codec']]
    if len(readable) < len(tracks):
        return 'One sound track is in a format the speech reader does not know.'
    if any(not t['duration'] and 'seconds' in t and t['seconds'] + t['offset'] + 1 < out['duration_s'] for t in readable):
        return 'The sound ends well before the video does.'
    return ''


def sound_level(path, tracks):
    levels = {audio_level(path, t) for t in tracks}
    return next(level for level in ('long', 'audible', 'silent') if level in levels)


# ------------------------------------------------------------------ location metadata: kinds only, never values

class Unbounded(Exception):
    """More boxes, or deeper ones, than any real video has: not read any further."""


MAX_BOXES = 200_000
SPACE = {b'free', b'skip', b'wide'}
READ_WHOLE = SPACE | {b'uuid', b'XMP_', b'keys', b'ilst', b'udta', b'stsd', b'hdlr'}
PLACE_WORDS = (b'location', b'latitude', b'longitude', b'iso6709', b'gps', b'geo:lat')
COORDINATES = re.compile(rb'[+-]\d{2,6}\.\d+[+-]\d{3,7}\.\d+|[+-]?\d{1,2}\.\d{4,}\s*,\s*[+-]?\d{1,3}\.\d{4,}')
# what may stand inside each box, from phones' and editing apps' files; the rest is never vouched for
BOXES = {kind: inside | SPACE for kind, inside in {
    b'': {b'ftyp', b'styp', b'sidx', b'ssix', b'pdin', b'prft', b'moov', b'moof', b'mfra', b'mdat', b'meta', b'udta', b'XMP_'},
    b'moov': location_check.MOOV_ALLOWED | {b'udta', b'meta'},
    b'trak': location_check.TRAK_ALLOWED | {b'udta', b'meta', b'load'},
    b'edts': {b'elst'}, b'mvex': {b'mehd', b'trex', b'trep'},
    b'mdia': location_check.MDIA_ALLOWED | {b'udta', b'meta'},
    b'minf': location_check.MINF_ALLOWED | {b'gmhd', b'nmhd', b'sthd', b'hmhd', b'dinf', b'udta', b'meta'},
    b'gmhd': {b'gmin', b'tmcd', b'text'},
    b'dinf': {b'dref'}, b'stbl': location_check.STBL_ALLOWED | {b'csgm', b'padb', b'senc', b'stsh'},
    b'moof': {b'mfhd', b'traf'}, b'mfra': {b'tfra', b'mfro'},
    b'traf': {b'tfhd', b'tfdt', b'trun', b'sbgp', b'sgpd', b'subs', b'saiz', b'saio', b'senc', b'sdtp'},
    b'meta': {b'hdlr', b'keys', b'ilst', b'udta'}, b'ilst': set(),
    b'udta': {b'meta', b'name', b'hnti', b'chpl', b'cprt', b'titl', b'dscp', b'auth', b'perf', b'gnre', b'albm', b'yrrc',
              b'kywd', b'date', b'AllF', b'SelO', b'WLOC', b'LOOP', b'XMP_', b'ilst', b'loci', b'tagc', b'cver'},
}.items()}


def unread_metadata(path, data):
    """Why location_check's reader can't vouch for every part of this file's metadata, or ''. Its own answer is left alone:
    a tag it found stays found."""
    for s in data.get('streams') or []:
        if s.get('codec_type') not in ('video', 'audio') and s.get('codec_tag_string') not in ('tmcd', 'mebx'):
            return 'It carries a data or subtitle track, which the location reader does not cover.'
        if (s.get('disposition') or {}).get('attached_pic'):
            return 'It carries a cover picture, which the location reader does not cover.'

    left = [MAX_BOXES]

    def boxes(f, start, end):
        for found in location_check._boxes(f, start, end):
            left[0] -= 1
            if left[0] < 0:
                raise Unbounded
            yield found

    def fits(f, start, end):
        try:
            return all(True for _ in boxes(f, start, end))
        except ValueError:
            return False

    def names_place(f, a, b):
        f.seek(a)
        blob = f.read(min(b - a, META_LIMIT)).replace(b'\0', b'').lower()      # UTF-16 text too
        return any(word in blob for word in PLACE_WORDS) or COORDINATES.search(blob)

    def walk(f, start, end, parent, depth):
        """The first reason found, or ''. A box the reader doesn't know, where it stands, is never vouched for."""
        if depth > 12:
            raise Unbounded
        for kind, a, b in boxes(f, start, end):
            if kind == b'uuid':
                f.seek(a)
                known = f.read(16) == XMP_UUID
            elif parent == b'ilst':
                known = kind != b'covr'
            else:
                known = kind in BOXES[parent] or parent == b'udta' and kind[:1] == b'\xa9'
            if not known:
                return 'It carries private or compressed metadata, which the location reader does not cover.'
            if kind in READ_WHOLE or kind[:1] == b'\xa9' or parent in (b'udta', b'ilst'):
                if b - a > META_LIMIT and kind not in SPACE:
                    return 'It carries private or compressed metadata, which the location reader does not cover.'
                if names_place(f, a, b):
                    return 'Its metadata may name a location, in a place the location reader does not cover.'
            if parent == b'ilst':
                for inner, ia, _ in boxes(f, a, b):
                    f.seek(ia)
                    if inner == b'data' and int.from_bytes(f.read(4)[1:], 'big') in (13, 14, 27):
                        return 'It carries a cover picture, which the location reader does not cover.'
            elif kind in BOXES:
                if kind == b'meta' and fits(f, a + 4, b):
                    a += 4
                if why := walk(f, a, b, kind, depth + 1):
                    return why
        return ''

    try:
        with open(path, 'rb') as f:
            return walk(f, 0, os.path.getsize(path), b'', 0)
    except (OSError, ValueError):
        return 'Its metadata could not be read through.'


def location_kind(label):
    """The contract's name for a tag location_check saw, or None when a plain word may only be ordinary text."""
    key = label.lower()
    word = key.rsplit(' ', 1)[-1]
    if word.endswith('iso6709'):
        return 'location.ISO6709'
    if key == 'quicktime ©xyz':
        return '©xyz'
    if word.startswith(('gpslatitude', 'gpslongitude', 'exif:gps')) or key == 'exif gps':
        return 'EXIF GPS'
    if (re.fullmatch(r'location(-[a-z]{3})?', key) or key in ('quicktime loci', 'com.apple.quicktime.location.name')
            or word in ('locationshown', 'locationcreated', 'iptc4xmpext:city', 'iptc4xmpcore:location', 'photoshop:city',
                        'photoshop:state', 'photoshop:country')):
        return 'Location metadata'
    return None


def location(path, data):
    path = Path(path)
    if path.suffix.lower() not in location_check.VIDEOS:
        return {'status': 'unknown', 'why': 'The location reader does not cover this video format.'}
    try:
        why = unread_metadata(path, data)
    except Unbounded:
        return {'status': 'unknown', 'why': 'Its metadata could not be read through.'}
    reading = location_check.inspect(path)
    kinds = sorted({kind for label in reading['found'] if (kind := location_kind(label))})
    if kinds:
        return {'status': 'present', 'found': kinds}
    if reading['found']:
        return {'status': 'unknown', 'why': 'Its metadata may name a location, in a field of an unfamiliar kind.'}
    if reading['state'] == 'unknown':
        return {'status': 'unknown', 'why': 'Its metadata could not be read through.'}
    return {'status': 'unknown', 'why': why} if why else {'status': 'none'}


# ------------------------------------------------------------------ the stages

def probe(ctx, folder, job, attempt, check):
    check()
    path = Path(job['inputs']['video'])
    check_file(path, 'inputs.video')
    if path.resolve().is_relative_to(Path(folder).resolve()):
        raise state.StudioError('output_dir_refused', 'Choose a job folder separate from the source video.')
    st = path.stat()
    info = delivery.probe(path, timeout=60, threads=2) if st.st_size else None
    if not info:
        raise state.StudioError('source_unreadable', 'The video file could not be read.')
    if not info.get('width') or not info.get('height'):
        raise state.StudioError('source_unreadable', 'This file has no readable picture track.')
    duration = info.get('duration_s')
    if not duration or not math.isfinite(duration) or duration < 0.1:
        raise state.StudioError('source_unreadable', 'The video must have at least a tenth of a second of picture.')
    check()
    if not picture_decodes(path):
        raise state.StudioError('source_unreadable', 'The first picture could not be decoded.')
    check()
    data = streams(path)
    if not data.get('streams'):
        raise state.StudioError('source_unreadable', 'The video file could not be read.')
    tracks = sound_tracks(data)
    if bool(tracks) != info['has_audio']:
        raise state.StudioError('source_unreadable', 'The video file could not be read.')
    out = {k: info[k] for k in ('duration_s', 'width', 'height', 'fps', 'hdr') if info.get(k) is not None}
    for key in CHECKS:
        if key != 'choices':
            out[key] = unchecked('This check was not requested.')
    if 'film_tv' in wanted(job):
        out['film_tv'] = unchecked('There is no local film or TV fingerprint database.')
    out['music'].update(looks_like_known_song='unknown', vocals='unknown', why=out['music']['reason'])
    out['location_metadata'] = location(path, data)
    out['rights'] = {'risk': 'unknown', 'reasons': [UNKNOWN_RIGHTS]}
    save(ctx, {'output': out, 'tracks': tracks, 'identity': identity(st), 'outputs': [], 'warnings': []})


def wanted(job):
    return set(job['inputs'].get('checks', CHECKS))


def identity(st):
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns]


def save(ctx, run):
    files.write_json(Path(ctx.dir) / RUN_FILE, run)


def resume(ctx, job, check):
    check()
    for left in Path(ctx.dir).glob('inspect-*'):            # a stop mid-reading leaves its sound and pictures here
        if left.is_dir() and not left.is_symlink():
            shutil.rmtree(left, ignore_errors=True)
    run = files.read_json(Path(ctx.dir) / RUN_FILE)
    path = Path(job['inputs']['video'])
    check_file(path, 'inputs.video')
    if identity(path.stat()) != run['identity']:
        raise state.StudioError('source_unreadable', 'The source changed during inspection. Submit it again.')
    return run


def worker(stage, ctx, request, timeout, check, scratch):
    """The stage's reading in its own process, under the PC lock: ended at the deadline (TimeoutError) or on a cancel. The
    wait for the lock has no part in the deadline. Nothing downloads: no first-use model, no network for the readers."""
    readers = request.pop('env', {})
    files.write_json(scratch / 'request.json', request)
    source = Path(os.environ.get('LETITEDIT_SETTINGS') or Path(paths.install_root()) / 'settings.json')
    settings = files.read_json(source)
    local = files.read_json(source.with_name('settings.local.json'))
    for name, mine in (('offline.json', settings), ('offline.local.json', local)):
        files.write_json(scratch / name, {**(mine if isinstance(mine, dict) else {}), 'model_downloads': 'never'})
    nowhere = 'http://127.0.0.1:9'
    env = {**os.environ, 'LETITEDIT_SETTINGS': str(scratch / 'offline.json'), 'HF_HUB_OFFLINE': '1',
           'HTTP_PROXY': nowhere, 'HTTPS_PROXY': nowhere, 'http_proxy': nowhere, 'https_proxy': nowhere,
           'LETITEDIT_WHISPER_CPU_THREADS': '4', 'OMP_NUM_THREADS': '2', 'OPENBLAS_NUM_THREADS': '1', 'MKL_NUM_THREADS': '2',
           # the readers' own temporary files (the file's sound) go when ours do, even from a reader that is ended
           'TEMP': str(scratch), 'TMP': str(scratch), 'TMPDIR': str(scratch), **readers}
    args = [sys.executable, str(Path(__file__).with_name('inspect_worker.py')), stage, str(scratch)]
    (scratch / 'reply.json').unlink(missing_ok=True)
    with render_lock.slot('Studio inspect ' + stage, caller_pids=render_lock.ancestors(), cancelled=lambda: check() or False):
        deadline = time.monotonic() + timeout
        with open(Path(ctx.dir) / LOG_FILE, 'wb') as log, render_lock.popen_tied(
                args, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log,
                creationflags=render_lock.background_flags()) as proc:
            try:
                while proc.poll() is None:
                    check()
                    if time.monotonic() >= deadline:
                        raise TimeoutError
                    try:
                        proc.wait(timeout=0.2)
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
    check()
    reply = files.read_json(scratch / 'reply.json') if proc.returncode == 0 else None
    if reply and 'error' in reply:
        raise state.StudioError(reply['error'], reply['message'])
    return reply


def temporary(ctx):
    return tempfile.TemporaryDirectory(dir=ctx.dir, prefix='inspect-', ignore_cleanup_errors=True)


def hear(ctx, job, run, check):
    """(words or None, voice heard, reason). A reader that stops without an answer gets one more go."""
    out, tracks = run['output'], run['tracks']
    heard = [t for t in tracks if t['codec']]
    with temporary(ctx) as tmp:
        scratch = Path(tmp)
        request = {'video': job['inputs']['video'], 'duration_s': out['duration_s'], 'tracks': [t['index'] for t in heard],
                   # read as it is only when the file's own length covers its one sound track
                   'mix': len(heard) > 1 or len(heard) < len(tracks) or any(
                       t.get('seconds', 0) + t['offset'] > out['duration_s'] + 0.5 for t in heard)}
        # The words are heard in this file now: never a transcript someone attached to it. Nothing is left in the cache.
        env = {'LETITEDIT_CACHE': str(scratch / 'cache'), 'LETITEDIT_TRANSCRIPT': ''}
        try:
            for _ in range(2):
                reply = worker('transcript', ctx, {**request, 'env': env}, 180 + 2 * out['duration_s'], check, scratch)
                if reply:
                    break
        except render_lock.LockTimeout as exc:
            raise state.StudioError('timeout', 'The PC was busy for too long to hear this video.') from exc
        except TimeoutError:
            return None, False, 'The local speech reader reached its time limit.'
        if not reply:
            return None, False, 'The installed speech reader could not transcribe this file.'
        offset = 0 if request['mix'] else heard[0]['offset']
        if reply.get('left'):
            run['warnings'] += [{'code': 'sound_partly_heard', 'message': 'Some stretches with a voice in them could not be '
                                'heard again, so words may be missing.'}]
        for word in reply['words']:
            for key in ('s', 'e'):
                word[key] = round(min(out['duration_s'], max(0, word[key] + offset)), 3)
        return reply['words'], reply['voice'], ''


def transcript(ctx, folder, job, attempt, check):
    run = resume(ctx, job, check)
    if 'transcript' not in wanted(job):
        return
    out, tracks = run['output'], run['tracks']
    readable = [t for t in tracks if t['codec']]
    run['level'] = None
    if not tracks:
        out['transcript'] = {'status': 'none_found'}
    elif out['duration_s'] > MAX_WORDS_S:
        out['transcript'] = unchecked(LONG_WORDS)
    elif not readable:
        out['transcript'] = unchecked('The sound is in a format the speech reader does not know.')
    elif any(t['language'] not in ENGLISH for t in readable):
        out['transcript'] = unchecked('The sound track is marked as another language. The installed reader uses English.')
    else:
        run['level'] = sound_level(job['inputs']['video'], readable)
        check()
        partly = unheard_sound(out, tracks)
        if not partly and run['level'] == 'audible' and any(lost_in_mono(job['inputs']['video'], t) for t in readable):
            partly = 'The sound channels cancel each other, so the speech reader cannot hear all of them.'
        check()
        words, voice, reason = {'silent': ([], False, ''), 'long': (None, False, LONG_WORDS)}.get(run['level']) or hear(
            ctx, job, run, check)
        if words is None:
            out['transcript'] = unchecked(reason)
        elif words:
            files.write_json(Path(folder) / 'transcript.json', {'words': words})
            run['outputs'] = [files.output_entry(folder, 'transcript.json', 'transcript')]
            out['transcript'] = {'status': 'found', 'path': 'transcript.json',
                                 'text': ' '.join(w['w'].strip() for w in words)[:4000]}
        elif partly:
            out['transcript'] = unchecked(partly)
        elif voice:
            out['transcript'] = unchecked('There may be a voice in the sound, but no words could be made out.')
        else:
            out['transcript'] = {'status': 'none_found'}
        if partly and len(readable) == len(tracks):
            run['warnings'] += [{'code': 'sound_partly_heard', 'message': partly + ' Words may be missing.'}]
        if len(readable) < len(tracks):
            run['warnings'] += [{'code': 'sound_track_unread', 'message': 'One sound track is in a format the speech reader '
                                'does not know. The words are from the others.'}]
    save(ctx, run)


def publish_frames(folder, scratch, item, check):
    evidence = Path(folder) / 'evidence'
    if evidence.is_symlink() or evidence.resolve() != Path(folder).resolve() / 'evidence':
        raise OSError('The evidence folder must be inside the job.')
    evidence.mkdir(exist_ok=True)
    outputs = []
    with tempfile.TemporaryDirectory(dir=evidence, prefix='tmp-') as tmp:
        for frame in item['frames']:
            check()
            name = Path(frame['path']).name
            if frame['path'] != 'evidence/' + name:
                raise OSError('Invalid evidence path.')
            media_privacy.copy_clean(scratch / name, Path(tmp) / name)
        for frame in item['frames']:
            name = Path(frame['path']).name
            os.replace(Path(tmp) / name, evidence / name)
            outputs.append(files.output_entry(folder, frame['path'], 'evidence', location_metadata='none'))
    return outputs


def pictures(ctx, folder, job, attempt, check):
    run = resume(ctx, job, check)
    requested = wanted(job) & {'watermarks', 'end_cards', 'choices'}
    if not requested:
        return
    out, reply, reason = run['output'], {}, NO_CREDIT
    for left in (Path(folder) / 'evidence').glob('tmp-*'):      # a stop mid-copy
        for file in left.iterdir():
            file.unlink()
        left.rmdir()
    with temporary(ctx) as tmp:
        scratch = Path(tmp)
        if out['duration_s'] > MAX_PICTURES_S:
            reason = 'The pictures are checked in videos up to five minutes long. This video is longer.'
        elif out['width'] * out['height'] > MAX_PICTURE:
            reason = 'The pictures are checked up to 4K. This video is larger.'
        else:
            request = dict(video=job['inputs']['video'], checks=sorted(requested), duration_s=out['duration_s'],
                           fps=out.get('fps'), hdr=out['hdr'])
            try:
                reply = worker('pictures', ctx, request, 40 + out['duration_s'], check, scratch) or {}
                reason = reply.get('picture_reason') or (NO_CREDIT if reply else 'The local picture check could not finish.')
            except TimeoutError:
                reason = 'The picture check reached its time limit.'
            except (OSError, state.StudioError, subprocess.SubprocessError):
                reason = 'The local picture check could not finish.'
        for key in requested & {'watermarks', 'end_cards'}:
            item = reply.get(key)
            out[key] = unchecked(reason)
            if item:
                try:
                    made = publish_frames(folder, scratch, item, check)
                except (OSError, state.StudioError):
                    out[key] = unchecked('A supporting frame could not be saved and verified free of location metadata.')
                else:
                    run['outputs'] = list({e['path']: e for e in run['outputs'] + made}.values())
                    out[key] = {'status': 'found', 'how': 'detector', 'items': [item]}
    run['cut_count'] = len(reply['cuts']) if 'cuts' in reply else None
    save(ctx, run)


def sound(ctx, folder, job, attempt, check):
    run = resume(ctx, job, check)
    if 'music' not in wanted(job):
        return
    out, level = run['output'], run.get('level')
    why = 'The sound could be music, voices or the place itself: there is no local check that tells them apart for certain.'
    found = None
    if not run['tracks']:
        why, found = 'The file has no sound track.', 'none_found'
    else:
        try:
            if level is None and out['duration_s'] <= MAX_WORDS_S:
                level = sound_level(job['inputs']['video'], run['tracks'])
            if level == 'silent' and not unheard_sound(out, run['tracks']):
                why, found = 'The whole sound track is silent.', 'none_found'
        except (OSError, state.StudioError, subprocess.SubprocessError):
            why = 'The sound could not be read through.'
    out['music'] = {**({'status': found, 'how': 'sound_analysis'} if found else unchecked(why)),
                    'looks_like_known_song': 'unknown', 'vocals': 'no' if found else 'unknown', 'why': why}
    save(ctx, run)


# ------------------------------------------------------------------ the result

RIGHTS = (('watermarks', 'A watermark credits another app.'), ('end_cards', 'The end card credits another app.'))


def rights(out):
    """Both app credits: high. One: medium. Nothing else weighs: a location tag, music or an unread check leaves unknown."""
    reasons = [line for key, line in RIGHTS if out[key]['status'] == 'found']
    return {'risk': ('unknown', 'medium', 'high')[len(reasons)], 'reasons': reasons or [UNKNOWN_RIGHTS]}


def hook(words):
    line = []
    for w in words:
        if line and (w['s'] - line[-1]['e'] > .7 or w['s'] >= 8):
            break
        line.append(w)
        if w['w'].endswith(('.', '?', '!')):
            break
    text = ' '.join(w['w'].strip() for w in line)
    return text, 'question' if text.endswith('?') else 'how_to' if text.casefold().startswith('how to ') else 'other'


def choices(ctx, folder, job, run):
    """What a file alone can tell, or None: a rate of 0 is a measurement in the schema, so a rate that wasn't measured can't
    be given."""
    out = run['output']
    words = []
    if run.get('cut_count') is None:
        return None
    if out['transcript']['status'] == 'found':
        words = files.read_json(Path(folder) / 'transcript.json')['words']
    elif out['transcript']['status'] != 'none_found':
        return None
    duration = out['duration_s']
    opening = ' '.join(w['w'].strip() for w in words if w['s'] < 3)
    line, kind = hook(words) if words and words[0]['s'] < 3 else (None, 'other')
    moments = []
    home = getattr(ctx, 'inputs', {}).get('home')
    if home:
        from letitedit.studio import library
        fid = library.file_id(job['inputs']['video'])
        moments = [dict(moment_id=m['moment_id'], file_id=fid, **{'in': m['in'], 'out': m['out']})
                   for m in library.read_ledger(home, fid)['moments']
                   if m.get('state', 'current') == 'current' and 0 <= m['in'] < m['out'] <= duration]
    return dict(look_id=None, hook_kind=kind, hook_line=line, first_3s=f'Heard: {opening}' if opening else
                'No words were recognised in the first three seconds.', duration_s=duration,
                cuts_per_min=round(60 * run['cut_count'] / duration, 2), words_per_min=round(60 * len(words) / duration, 2),
                caption_style=None, music_kind='none' if out['music']['status'] == 'none_found' else 'unknown',
                broll_share=None, moments=moments, measured=['duration_s', 'cuts_per_min', 'words_per_min'])


def write(ctx, folder, job, attempt, check):
    run = resume(ctx, job, check)
    out, warnings = run['output'], list(run['warnings'])
    out['rights'] = rights(out)
    if 'choices' in wanted(job):
        choice = choices(ctx, folder, job, run)
        if choice:
            out['choices'] = choice
        else:
            warnings.append({'code': 'choices_unavailable', 'message': 'The word rate or cut rate could not be measured.'})
    return {'__result__': True, 'output': out, 'outputs': run['outputs'], 'warnings': warnings}


STAGES = [('probe', probe), ('transcript', transcript), ('pictures', pictures), ('sound', sound), ('write', write)]
