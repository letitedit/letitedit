"""One of inspect's media readings, in its own process: the job ends it at its deadline or on a cancel, and every program
it starts ends with it. `transcript` hears the file with the product's own reader; `pictures` reads sampled frames."""
import subprocess
import sys
import traceback
import wave
from pathlib import Path

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from letitedit.core import media, render_lock
from letitedit.studio import files, state

MIX_S = 1300         # past the twenty minutes the words are read in: a track that starts hours late isn't written out
GAP_S = 0.35        # voice this long with no word on it is heard again by itself
PAD_S = 0.4
MAX_AGAIN = 60       # stretches heard again, the longest first
MARKS = ' .,?!-–—…♪"'          # a mark alone (what music can read as) is no word
SILENCE_SAYS = {'thankyou', 'thanks', 'thanksforwatching', 'thankyouforwatching', 'you', 'bye', 'byebye'}
# what the reader says to noise or music: not words when that is all it says and nothing in the file is a voice


def sound(args, wav):
    run = subprocess.run([str(media.ffmpeg()), '-v', 'error', '-nostdin', '-y', '-threads', '2', *args, '-ac', '1', '-ar', '16000',
                          '-c:a', 'pcm_s16le', str(wav)], capture_output=True, timeout=300)
    if run.returncode or not wav.is_file():
        raise media.UnreadableMedia('The sound could not be decoded.')
    return str(wav)


def mixed(video, tracks, scratch):
    """Every sound track a person could hear, in one private file (their start times kept)."""
    chains = [f'[0:{n}]aresample=16000:async=1:first_pts=0,aformat=channel_layouts=mono[a{n}]' for n in tracks]
    join = ''.join(f'[a{n}]' for n in tracks) + f'amix=inputs={len(tracks)}:duration=longest:normalize=0[out]'
    return sound(['-i', str(video), '-filter_complex', ';'.join([*chains, join]), '-map', '[out]', '-t', str(MIX_S)],
                 scratch / 'mix.wav')


def unheard(voice, words):
    """The parts of the voice stretches that no word covers."""
    out = []
    for a, b in voice:
        at = a
        for w in sorted((w for w in words if w['e'] > a and w['s'] < b), key=lambda w: w['s']):
            if w['s'] - at >= GAP_S:
                out.append((at, w['s']))
            at = max(at, w['e'])
        if b - at >= GAP_S:
            out.append((at, b))
    return out


def plain(word):
    return ''.join(c for c in word['w'].lower() if c.isalnum())


def complete(path, duration, scratch):
    """The product's words (its re-heard stretches included), and the words of any voice they leave out: complete
    rather than tidy. A word the second hearing replaced is kept when that hearing doesn't say it."""
    from letitedit.footage import speech, word_reheard
    from letitedit.sound import music
    words = speech.words(path)
    try:
        out = word_reheard.overlay(path, words, hear=True)
    except Exception:  # noqa: BLE001 - a second hearing that fails takes no word away
        traceback.print_exc()
        out = words
    kept = {(w['w'], w['s'], w['e']) for w in out}
    for w in words:
        if (w['w'], w['s'], w['e']) not in kept and not any(
                plain(x) == plain(w) and x['e'] > w['s'] - 0.2 and x['s'] < w['e'] + 0.2 for x in out):
            out = [*out, w]
    voice = music.voice_times(path)
    # A word drawn out over seconds covers no voice: what is said inside it (a restart, a name) is heard by itself.
    long = [w for w in out if speech.stretched(w)]
    again = sorted(unheard(voice, [w for w in out if w not in long]), key=lambda gap: gap[0] - gap[1])
    left, again = again[MAX_AGAIN:], again[:MAX_AGAIN]
    for n, (a, b) in enumerate(again):
        start = max(0.0, a - PAD_S)
        part = sound(['-ss', f'{start:.3f}', '-t', f'{min(b + PAD_S, duration) - start:.3f}', '-i', str(path), '-vn'],
                     scratch / f'part-{n}.wav')
        heard = [dict(w, s=round(w['s'] + start, 3), e=round(w['e'] + start, 3)) for w in speech.words(part)]
        out = [*out, *(w for w in heard if a - 0.1 <= (w['s'] + w['e']) / 2 <= b + 0.1
                       and not any(plain(x) == plain(w) and x['s'] < w['e'] and x['e'] > w['s'] for x in long))]
    if not voice and ''.join(plain(w) for w in out) in SILENCE_SAYS:
        out = []
    out = sorted((w for w in out if w['w'].strip(MARKS)), key=lambda w: (w['s'], w['e']))
    return {'words': [{key: w[key] for key in ('w', 's', 'e', 'p') if key in w} for w in out], 'voice': bool(voice),
            'left': len(left)}


def transcript(request, scratch):
    path = request['video']
    duration = request['duration_s']
    if request['mix']:
        path = mixed(path, request['tracks'], scratch)
        with wave.open(path) as wav:
            duration = wav.getnframes() / wav.getframerate()
        if duration > MIX_S - 1:
            raise state.StudioError('source_unreadable', 'The sound track holds gaps too long to read. Export the video again.')
    return complete(path, duration, scratch)


def main(stage, scratch):
    request = files.read_json(scratch / 'request.json')
    try:
        with render_lock.tied():
            if stage == 'pictures':
                from letitedit.studio.inspect_pictures import pictures
                reply = pictures(request, scratch)
            else:
                reply = transcript(request, scratch)
    except media.UnreadableMedia:
        reply = {'error': 'source_unreadable', 'message': 'The sound track could not be decoded.'}
    except state.StudioError as exc:
        reply = {'error': exc.code, 'message': str(exc)}
    files.write_json(scratch / 'reply.json', reply)


if __name__ == '__main__':
    main(sys.argv[1], Path(sys.argv[2]))
