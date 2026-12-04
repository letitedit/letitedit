"""Make one sketch entry in a disposable folder. The job process enforces its deadline."""
from __future__ import annotations

import errno
import stat
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PIL import Image, ImageOps
from letitedit.core import media, render_lock
from letitedit.studio import contract_schemas as contract
from letitedit.studio import delivery, files, library, media_privacy, state, still_media


class Refusal(state.StudioError):
    def __init__(self, code, field, message):
        super().__init__(code, message)
        self.field = field


def check_file(path, field):
    try:
        info = path.stat()
    except FileNotFoundError:
        raise Refusal('source_missing', field, 'The source file is missing.')
    except OSError:
        raise Refusal('source_unreadable', field, 'The source file cannot be read.')
    # FILE_ATTRIBUTE_OFFLINE, RECALL_ON_OPEN, RECALL_ON_DATA_ACCESS. stat reads attributes only.
    if getattr(info, 'st_file_attributes', 0) & (0x1000 | 0x40000 | 0x400000):
        raise Refusal('source_cloud_only', field, 'Windows reports that this file needs to be recalled.')
    if not stat.S_ISREG(info.st_mode):
        raise Refusal('source_unreadable', field, 'The source must be a regular file.')


moments = lru_cache(library.moments)      # a clip may name 30, and one worker makes one entry


def resolve(source, home, field):
    if 'path' in source:
        path = Path(source['path'])
        check_file(path, field + '.path')
        return path, None
    field += '.moment_id'
    ledger, moment = moments(home).get(source['moment_id'], ({}, None))
    if moment is None or moment.get('state') == 'retired':
        raise Refusal('moment_unknown', field, 'The moment was not found in this Studio index.')
    failure = Refusal('source_missing', field, 'The indexed file is missing.')
    for name in ledger.get('paths', []):
        path = Path(name)
        try:
            check_file(path, field)
            return path, moment
        except Refusal as exc:
            failure = exc
    raise failure


def end_time(value, end, field, reason='time_outside_source'):
    if not 0 <= value <= end + 0.1 + 1e-9:
        raise Refusal(reason, field, 'The requested time is outside the source.')
    return min(value, end)


def picture_time(at, duration, moment):
    if moment:
        start, end = moment['in'], moment['out']
        if at is None:
            at = (moment.get('best_frame_s') or {}).get('value')
            at = (start + end) / 2 if at is None else at
        else:
            at = start + end_time(at, end - start, 'source.at')
    return end_time(duration * 0.4 if at is None else at, duration, 'source.at')


def source_for_job(source, home, field, scratch):
    path, moment = resolve(source, home, field)
    folder = scratch.parents[1].resolve()
    real = path.resolve()
    if real.is_relative_to(folder) or folder.is_relative_to(real.parent):
        raise Refusal('source_unreadable', field, 'Choose a job folder separate from this source.')
    return path, moment


def probe(path, field, threads=2):
    info = delivery.probe(path, timeout=130, threads=threads)
    if not info or not info.get('width'):
        raise Refusal('source_unreadable', field, 'The source has no readable picture.')
    if info['hdr'] == 'unknown':
        raise Refusal('hdr_not_supported', field, 'The source colour transfer could not be identified.')
    return info


def ffmpeg(args, threads, what):
    return delivery._run([media.ffmpeg(), '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                          '-filter_threads', threads, '-filter_complex_threads', threads, *args],
                         what, heavy=False, timeout=120)


def crop_filter(width, height):
    return (f'scale={width}:{height}:force_original_aspect_ratio=increase:force_divisible_by=2:'
            f'reset_sar=1:flags=lanczos,crop={width}:{height},setsar=1')


def video_frame(source, at, info, size, output):
    fps = info.get('fps') or 30
    duration = info.get('duration_s') or 0
    seek = min(at, max(0, duration - 1 / fps)) if duration else at
    hdr = delivery.needs_tonemap(info)
    chain = [delivery.TONEMAP] if hdr else []
    # Convert the transfer as well as the matrix: the untagged JPEG contains sRGB samples.
    primaries = 'bt709' if hdr else info.get('primaries') or 'bt709'
    transfer = 'bt709' if hdr else info.get('transfer') or 'bt709'
    matrix = 'bt709' if hdr else info.get('matrix') or 'bt709'
    chain += [crop_filter(*size), f'zscale=pin={primaries}:tin={transfer}:min={matrix}:'
              'p=bt709:t=iec61966-2-1:m=gbr,format=gbrp,format=rgb24']
    try:
        ffmpeg(['-threads', 2, '-ss', str(seek), '-i', source, '-map', '0:V:0', '-vf', ','.join(chain),
                '-frames:v', 1, '-threads', 2, output], 2, 'the sketch frame')
    except state.StudioError as exc:
        if hdr:
            raise Refusal('hdr_not_supported', 'source', 'The source could not be tone-mapped to SDR.') from exc
        raise
    if not output.is_file():
        raise Refusal('source_unreadable', 'source.at', 'The requested frame could not be decoded.')


def picture(entry, home, scratch):
    source = entry['source']
    path, moment = source_for_job(source, home, 'source', scratch)
    size = contract.SKETCH_SIZES['picture'][entry['size']]
    decoded = scratch / 'decoded.png'
    if path.suffix.lower() in still_media.PHOTOS:
        end_time(source.get('at', 0), 0, 'source.at')
        if path.suffix.lower() in ('.heic', '.heif'):
            info = probe(path, 'source')
            if delivery.needs_tonemap(info):
                video_frame(path, 0, info, size, decoded)
            else:
                still_media.decode(path, decoded, threads=2, heavy=False)
        else:
            still_media.decode(path, decoded, threads=2, heavy=False)
    else:
        info = probe(path, 'source')
        at = picture_time(source.get('at'), info.get('duration_s') or 0, moment)
        video_frame(path, at, info, size, decoded)
    with Image.open(decoded) as image:
        upright = ImageOps.fit(image.convert('RGB'), size, method=Image.Resampling.LANCZOS)
        upright.save(scratch / 'image.jpg', quality=88)
    media_privacy.ensure_clean(scratch / 'image.jpg')
    return dict(width=size[0], height=size[1], duration_s=0, shots=1, has_sound=False, image='image.jpg')


def main(scratch):
    spec = files.read_json(scratch / 'request.json')
    entry = spec['entry']
    try:
        with render_lock.tied():
            if entry['type'] == 'picture':
                answer = picture(entry, Path(spec['home']), scratch)
            else:
                from letitedit.studio.sketch_clip import clip
                answer = clip(entry, Path(spec['home']), scratch)
        row = dict(id=entry['id'], type=entry['type'], status='made', **answer)
    except (state.StudioError, OSError, ValueError, subprocess.TimeoutExpired, Image.DecompressionBombError) as exc:
        code = exc.code if isinstance(exc, state.StudioError) else 'source_unreadable'
        if getattr(exc, 'errno', None) == errno.ENOSPC:
            code = 'disk_full'
        if isinstance(exc, subprocess.TimeoutExpired):
            code = 'source_slow'
        row = dict(id=entry['id'], status='refused', reason=code,
                   field=getattr(exc, 'field', 'source' if entry['type'] == 'picture' else 'sources'), message=str(exc))
    files.write_json(scratch / 'reply.json', row)


if __name__ == '__main__':
    main(Path(sys.argv[1]))
