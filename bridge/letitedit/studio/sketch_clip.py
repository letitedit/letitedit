"""A centre-cropped 30 fps sketch, with a single AAC encode across its straight cuts."""
from __future__ import annotations

import math
from PIL import Image

from letitedit.studio import contract_schemas as contract
from letitedit.studio import delivery, media_privacy, state
from letitedit.studio.sketch_worker import Refusal, crop_filter, end_time, ffmpeg, probe, source_for_job, video_frame

FPS = 30
SAMPLES_PER_FRAME = 48000 // FPS


def frame_counts(lengths, target):
    total = sum(lengths)
    budget = math.floor(min(total, target) * FPS + 1e-8)
    if budget < len(lengths):
        raise Refusal('range_outside_source', 'sources', 'The ranges are too short to show every shot at 30 fps.')
    # Round cumulative boundaries once. Reserve one frame for each of the remaining cuts.
    elapsed = 0
    previous = 0
    counts = []
    for index, length in enumerate(lengths, 1):
        elapsed += length
        boundary = min(budget - len(lengths) + index, max(previous + 1, round(elapsed / total * budget)))
        counts.append(boundary - previous)
        previous = boundary
    return counts


def shot_sources(entry, home, scratch):
    shots = []
    for index, source in enumerate(entry['sources']):
        field = f'sources.{index}'
        path, moment = source_for_job(source, home, field, scratch)
        info = probe(path, field, threads=4)
        end = end_time(source['out'], info.get('duration_s') or 0, field + '.out', 'range_outside_source')
        start = source['in']
        if end <= start or moment and (start < moment['in'] or end > moment['out'] + 1e-8):
            raise Refusal('range_outside_source', field, 'The range must have positive length inside this source.')
        shots.append((path, start, end, info))
    return shots


def encode_shot(shot, frames, size, kbps, output):
    path, start, end, info = shot
    seconds = frames / FPS
    opts = ['-threads', 4, '-ss', start, '-t', min(end - start, seconds), '-i', path]
    audio = '0:a:0'
    if not info['has_audio']:
        opts += ['-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo']
        audio = '1:a:0'
    chain = [crop_filter(*size)]
    hdr = delivery.needs_tonemap(info)
    if hdr:
        chain.append(delivery.TONEMAP)
    else:
        primaries = info.get('primaries') or 'bt709'
        transfer = info.get('transfer') or 'bt709'
        matrix = info.get('matrix') or 'bt709'
        chain.append(f'zscale=pin={primaries}:tin={transfer}:min={matrix}:p=bt709:t=bt709:m=bt709:r=tv')
    chain += ['format=yuv420p', 'fps=30:start_time=0', 'tpad=stop_mode=clone:stop_duration=0.5', f'trim=end_frame={frames}']
    # PCM until the join avoids a new AAC encoder delay at each cut.
    samples = frames * SAMPLES_PER_FRAME
    af = f'aresample=48000:async=1:first_pts=0,apad,atrim=end_sample={samples}'
    try:
        ffmpeg([*opts, '-map', '0:V:0', '-map', audio, '-vf', ','.join(chain), '-af', af,
                '-c:v', 'libx264', '-threads:v', 4, '-preset', 'veryfast', '-profile:v', 'high',
                '-pix_fmt', 'yuv420p', '-bf', 0, '-b:v', f'{kbps}k', '-maxrate', f'{kbps}k',
                '-bufsize', f'{kbps}k', *delivery.SDR_TAGS, '-video_track_timescale', 90000,
                '-c:a', 'pcm_s16le', '-ar', 48000, '-ac', 2, '-map_metadata', -1, '-map_chapters', -1,
                '-t', seconds, output], 4, 'a sketch shot')
    except state.StudioError as exc:
        if hdr:
            raise Refusal('hdr_not_supported', 'sources', 'The shot could not be tone-mapped to SDR.') from exc
        raise


def clip(entry, home, scratch):
    shots = shot_sources(entry, home, scratch)
    counts = frame_counts([end - start for _, start, end, _ in shots], entry['target_s'])
    seconds = sum(counts) / FPS
    size = contract.SKETCH_SIZES['clip'][entry['size']]
    cap = contract.sketch_options()['limits']['max_bytes']
    kbps = min(800, int(cap * 8 * 0.94 / seconds / 1000) - 96)
    playlist = []
    for index, (shot, frames) in enumerate(zip(shots, counts)):
        part = scratch / f'shot-{index:02d}.mov'
        encode_shot(shot, frames, size, kbps, part)
        playlist.extend([f"file '{part.name}'", f'duration {frames / FPS:.9f}'])
    manifest = scratch / 'shots.ffconcat'
    manifest.write_text('\n'.join(playlist) + '\n', encoding='ascii')
    raw = scratch / 'joined.mp4'
    ffmpeg(['-f', 'concat', '-safe', 1, '-i', manifest, '-map', '0:v:0', '-map', '0:a:0',
            '-c:v', 'copy', '-video_track_timescale', 90000, '-c:a', 'aac', '-threads:a', 1,
            '-b:a', '96k', '-map_metadata', -1, '-map_chapters', -1, '-movflags', '+faststart', raw],
           4, 'the joined sketch')
    video = scratch / 'video.mp4'
    media_privacy.copy_clean(raw, video, faststart=True)
    if video.stat().st_size > cap:
        raise Refusal('cannot_fit_size', 'target_s', 'The cleaned clip exceeds 8,000,000 bytes.')
    actual = probe(video, 'sources', threads=4)
    ok, _ = delivery.plain_sdr(actual)
    if (not ok or actual['acodec'] != 'aac' or (actual['width'], actual['height']) != size or
            actual['fps'] != FPS or abs(actual['duration_s'] - seconds) > 1 / FPS or
            any(actual[key] != 'bt709' for key in ('transfer', 'primaries', 'matrix'))):
        raise Refusal('render_failed', 'sources', 'The final clip failed the picture or sound format check.')
    frame = scratch / 'poster.png'
    video_frame(video, 0, actual, size, frame)
    with Image.open(frame) as image:
        image.convert('RGB').save(scratch / 'poster.jpg', quality=88)
    media_privacy.ensure_clean(scratch / 'poster.jpg')
    return dict(video='video.mp4', poster='poster.jpg', width=size[0], height=size[1],
                duration_s=actual['duration_s'], shots=len(shots), has_sound=any(s[3]['has_audio'] for s in shots))
