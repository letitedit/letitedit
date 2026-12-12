"""Video and audio files through the bundled ffmpeg and ffprobe (in the install folder's app\\).

    ffmpeg(), ffprobe()                 the programs' paths (LETITEDIT_ROOT honoured, read each call)
    probe(path)                         ffprobe's format and streams, as a dict (90 s limit)
    audio_streams(path)                 how many audio streams a file has; UnreadableMedia when it can't be read
    UnreadableMedia, unreadable(path, what, detail)
                                        a file that couldn't be read or decoded just now (a cloud drive offline, a file
                                        still syncing, a damaged file): nothing measured from such a read is cached
    verify_video(path, duration=None, profile=None)
                                        an export's checks: a video stream, the length within 0.15 s, the project's size,
                                        frame rate and scan, and a full decode; raises ValueError or RuntimeError on a
                                        failure, else returns what it measured

A fuller FFmpeg, for features missing from a particular build:
    own_full_ffmpeg()                   LETITEDIT_FULL_FFMPEG, else ~/.local/bin/ffmpeg, when it exists; else None
    fetched_ffmpeg(feature=None, required=True)
                                        the build letitedit downloads on first use (manifest 'ffmpeg-vidstab', one exact
                                        GPL build): LETITEDIT_VIDSTAB_FFMPEG, else the one unpacked under <models> (the
                                        pinned build, else an earlier download). With a feature named, a missing one is
                                        fetched through first_use. The path may not exist
    text_ffmpeg(feature)                on Linux the bundled program if it has the filters (an explicit override wins);
                                        elsewhere own_full_ffmpeg(), else fetched_ffmpeg(). Raises TextFFmpegMissing
    draws_text(*graphs)                 whether filter chains or graphs use drawtext, ass or subtitles
    missing_text_filter(stderr, program)
                                        plain words when a run failed because its FFmpeg lacks one of those; else None
"""
from __future__ import annotations

import functools
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

from . import paths
from .proc import run_tool
from letitedit.core import host

FETCHED_FFMPEG = 'ffmpeg-vidstab'
_TEXT_FILTER = re.compile(r'(?:^|[,;\]])\s*(?:drawtext|ass|subtitles)(?=\s*(?:[=@,;\[]|$))')
_fetching = threading.Lock()     # one thread downloads and unpacks; none runs a half-unpacked program
_WITHOUT_IT = ('What works without it: put the words in a {graphic} item (text_pop, title_card, lower_third or custom '
               'code) or in captions.')


def ffmpeg():
    return host.app_program('ffmpeg', Path(paths.install_root()) / 'app')


def ffprobe():
    return host.app_program('ffprobe', Path(paths.install_root()) / 'app')


class TextFFmpegMissing(RuntimeError):
    """Text asked of FFmpeg can't be drawn on this PC just now; the message says what it needs and what works instead."""


def own_full_ffmpeg():
    path = Path(os.environ.get('LETITEDIT_FULL_FFMPEG') or Path.home() / '.local' / 'bin' / host.exe('ffmpeg'))
    return path if path.is_file() else None


def _fetched_path():
    if os.environ.get('LETITEDIT_VIDSTAB_FFMPEG'):
        return Path(os.environ['LETITEDIT_VIDSTAB_FFMPEG'])
    from letitedit.core import model_fetch
    unpacked = model_fetch.MODELS_HOME / FETCHED_FFMPEG / 'extracted'
    earlier = unpacked / 'ffmpeg-n8.1-latest-win64-gpl-8.1' / 'bin' / host.exe('ffmpeg')
    try:        # a build unpacks into a folder with the zip's own name
        usual = unpacked / Path(model_fetch.entry(FETCHED_FFMPEG)['files'][0]['path']).stem / 'bin' / host.exe('ffmpeg')
    except (OSError, ValueError, LookupError):      # no manifest
        usual = earlier
    return next((p for p in (usual, earlier, *sorted(unpacked.glob('ffmpeg-*/bin/' + host.exe('ffmpeg'))))
                 if p.is_file()), usual)


def fetched_ffmpeg(feature=None, required=True):
    if not feature:
        return _fetched_path()      # only looking: never waits for a download
    with _fetching:
        path = _fetched_path()
        # the download is a Windows build; an explicit LETITEDIT_VIDSTAB_FFMPEG is never replaced by one
        if host.WINDOWS and not path.is_file() and not os.environ.get('LETITEDIT_VIDSTAB_FFMPEG'):
            from letitedit.core import first_use
            first_use.forget(FETCHED_FFMPEG)        # there earlier in this process, gone now: asked again
            if required:
                first_use.need(models=[FETCHED_FFMPEG], feature=feature)
            else:
                first_use.optional([FETCHED_FFMPEG], feature=feature)
            path = _fetched_path()
        return path


def _no_text(why):
    return ("Drawing this text needs an FFmpeg with libass and drawtext, which the editor's own doesn't have. "
            f'{why.strip().rstrip(".")}. {_WITHOUT_IT}')


@functools.lru_cache(maxsize=8)
def _has_text_filters(program, modified_ns):
    listing = run_tool([program, '-hide_banner', '-filters'], timeout=10)
    filters = {cols[1] for line in listing.splitlines() if len(cols := line.split()) >= 3}
    return {'ass', 'subtitles', 'drawtext'} <= filters


def text_ffmpeg(feature='text layers'):
    own = own_full_ffmpeg()
    if sys.platform.startswith(('linux', 'darwin')) and not host.WINDOWS and \
            not (own and os.environ.get('LETITEDIT_FULL_FFMPEG')):
        bundled = host.own_program('ffmpeg', Path(paths.install_root()) / 'app')
        try:
            if _has_text_filters(bundled.resolve(strict=True), bundled.stat().st_mtime_ns):
                return bundled
        except (OSError, RuntimeError, subprocess.TimeoutExpired):
            pass  # older or incomplete install: try the existing alternatives
    if own:
        return own
    try:
        path = fetched_ffmpeg(feature)
    except Exception as ex:  # noqa: BLE001 - declined, offline or no room: said in plain words
        from letitedit.core import model_fetch
        why = (ex.plain or model_fetch.UNFINISHED
               if isinstance(ex, model_fetch.FetchError) else str(ex))
        raise TextFFmpegMissing(_no_text(f"The one letitedit downloads on first use isn't available: {why}")) from ex
    if path.is_file():
        return path
    if not host.WINDOWS:
        raise TextFFmpegMissing(_no_text('letitedit has none to download for this system; LETITEDIT_FULL_FFMPEG names '
                                         'one to use'))
    raise TextFFmpegMissing(_no_text(f"The one letitedit downloads on first use isn't at {path}"))


def draws_text(*graphs):
    # quoted values and escaped characters are option values, never filter names
    return any(_TEXT_FILTER.search(re.sub(r"\\.|'[^']*'", '', g)) for g in graphs if isinstance(g, str))


def missing_text_filter(stderr, program):
    found = re.search(r"No such filter: '(drawtext|ass|subtitles)'", stderr or '')
    if not found:
        return None
    if sys.platform.startswith(('linux', 'darwin')) and not host.WINDOWS:
        return (f"Drawing this text needs an FFmpeg with libass and drawtext. {program} has no {found[1]} filter. "
                f"Clear LETITEDIT_FULL_FFMPEG to try the packaged FFmpeg, or name a build with those filters. {_WITHOUT_IT}")
    return _no_text(f'The one in use, {program}, has no {found.group(1)} filter (LETITEDIT_FULL_FFMPEG or '
                    "~/.local/bin/ffmpeg is used before letitedit's download)")


class UnreadableMedia(OSError):
    """A media file that could not be read or decoded just now. Nothing measured from that read is cached, so asking
    again reads the file again."""


def unreadable(path, what='it', detail=''):
    """An UnreadableMedia saying so in plain words (what: 'the sound', 'the picture' ...)."""
    tail = (detail or '').strip()
    tail = f' ({tail[-300:]})' if tail else ''
    return UnreadableMedia(f"Couldn't read {what} of {Path(str(path)).name} just now{tail}. Nothing from this read was "
                           'saved, so asking again reads it again (a file on a cloud drive may be offline or still syncing).')


def audio_streams(path):
    """How many audio streams the file has (0: it has no sound track). Raises UnreadableMedia when ffprobe can't read
    the file."""
    import subprocess
    r = subprocess.run([str(ffprobe()), '-v', 'error', '-select_streams', 'a', '-show_entries', 'stream=index',
                        '-of', 'csv=p=0', str(path)], capture_output=True, text=True, errors='replace', timeout=90,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if r.returncode != 0:
        raise unreadable(path, 'the file', r.stderr)
    return len([line for line in r.stdout.splitlines() if line.strip()])


def probe(path):
    return json.loads(run_tool([ffprobe(), '-v', 'error', '-show_format', '-show_streams', '-of', 'json', path],
                               timeout=90))


def verify_video(path, duration=None, profile=None):
    info = probe(path)
    video = next((s for s in info['streams'] if s['codec_type'] == 'video'), None)
    if not video:
        raise ValueError('Export has no video stream')
    actual = float(info['format']['duration'])
    if duration is not None and abs(actual - duration) > .15:
        raise ValueError(f'Duration mismatch: expected {duration}, got {actual}')
    if profile and (video['width'], video['height']) != (profile['width'], profile['height']):
        raise ValueError('Export dimensions do not match project')
    rate_num, rate_den = map(int, video.get('avg_frame_rate', '0/1').split('/'))
    rate = rate_num / rate_den if rate_den else 0
    if profile and profile.get('fps') and abs(rate - profile['fps']) > .001:
        raise ValueError('Export frame rate does not match project')
    if profile and profile.get('progressive') and video.get('field_order') not in ('progressive', 'unknown', None):
        raise ValueError('Progressive project unexpectedly exported interlaced')
    run_tool([ffmpeg(), '-v', 'error', '-xerror', '-i', path, '-f', 'null', '-'])
    return {'duration_s': actual, 'width': video['width'], 'height': video['height'], 'fps': rate,
            'field_order': video.get('field_order'), 'codec': video['codec_name'], 'full_decode_passed': True}
