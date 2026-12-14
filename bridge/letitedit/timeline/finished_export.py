"""What an export may reuse: a finished MP4, its picture pieces and its sound.

A piece is named by what it draws (timeline_model.range_fingerprint: the clips, effects and the files they read), the
engine, the encoder settings and the fonts of its titles. What none of that can tell apart (a clock, a web page, a
playlist, a face that isn't on this PC) is reused only by the export that drew it, when it is resumed.

A file up to timeline_model.CONTENT_HASH_BYTES is told by its content, a bigger one (footage) by its size and date, so
an export never reads the footage through before it starts."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat

from letitedit.core import font_env, host
from letitedit.timeline import timeline_model as tm


VERSION = 4
SETTINGS = ('preset', 'encode', 'preview', 'first', 'last', 'fps', 'chunk_s', 'loudness', 'true_peak', 'qc')
GENERATORS = {'color', 'colour', 'tone'}
FILES = {'avformat', 'avformat-novalidate', 'qimage', 'pixbuf', 'timewarp'}
# A manifest, nested timeline or web page can change without a change to the file that names its inputs.
INDIRECT = {'.mlt', '.xml', '.m3u', '.m3u8', '.mpd', '.ffconcat', '.html', '.htm', '.svg', '.svgz'}
FILE_PROPERTY = re.compile(r'(?:^|[.:_])(?:resource|file|filename|fontfile|lut|mask|luma|path|asset)$', re.I)
TITLES = {'qtext', 'dynamictext', 'subtitle', 'pango', 'avfilter.drawtext'}       # effects that only draw
WIPE = re.compile(r'%luma\d+\.pgm')       # one of the engine's own wipe shapes
FILE_END = re.compile(r'\.[a-z][a-z0-9]{0,7}$', re.I)


def stamp(path):
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or not info.st_size:
        raise ValueError('not a usable file')
    return {'path': str(path.resolve(strict=True)), 'size': info.st_size, 'mtime_ns': info.st_mtime_ns,
            'ctime_ns': info.st_ctime_ns, 'ino': info.st_ino}


def _hash(values):
    return hashlib.sha256(json.dumps(values, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _self_contained(header):
    """Every format that sends the engine on to other files (an ffconcat list, a playlist, a manifest, a project) is
    text, under any name, even .mp4; footage, pictures and music are not. A byte order mark is text too."""
    return (any(byte < 9 or 13 < byte < 32 or byte > 126 for byte in header)
            and not header.startswith((b'\xef\xbb\xbf', b'\xff\xfe', b'\xfe\xff')))


def _identify(path, media=False, whole=False):
    """The content of a small file (whole: of any), else its size and date."""
    mark = stamp(path)
    with path.open('rb') as stream:
        if media and not _self_contained(stream.read(16)):
            raise ValueError('a list of other files')
        if whole or mark['size'] <= tm.CONTENT_HASH_BYTES:
            stream.seek(0)
            told_by = hashlib.file_digest(stream, 'sha256').hexdigest()
        else:
            told_by = mark['mtime_ns']
    if stamp(path) != mark:
        raise ValueError('file changed during verification')
    return [mark['path'], mark['size'], told_by]


class Files:
    """The marks of the files one export uses. Read before the PC's render lock is taken, so under it only a file
    that changed meanwhile is read again."""

    def __init__(self, cancelled=lambda: False):
        self.cancelled, self.known = cancelled, {}

    def mark(self, path, media=False, whole=False):
        if self.cancelled():
            raise InterruptedError('Cancelled')
        key = json.dumps([stamp(path), media, whole])
        if key not in self.known:
            self.known[key] = _identify(path, media, whole)
        return self.known[key]


def _node_inputs(node, folder, read):
    """Resolve one service's files and faces. An exception makes its scope ineligible for reuse."""
    from letitedit.catalogs import fonts
    props = {**node.attrib, **tm.props(node)}
    service = props.get('mlt_service', '').lower()
    if service in ('webvfx', 'xml', 'xml-string', 'pango', 'avfilter.drawtext'):
        raise ValueError('indirect render inputs')
    if props.get('letitedit_ai:code_scene') and service in GENERATORS:
        raise ValueError('a scene that is not drawn yet')     # the export puts its movie here (code_scenes)
    if node.tag in ('producer', 'chain') and service not in GENERATORS:
        if service not in FILES or not props.get('resource'):
            raise ValueError('unknown producer')
    if service in ('qtext', 'dynamictext', 'subtitle') and not props.get('family', '').strip():
        raise ValueError('unspecified text face')
    if service == 'dynamictext' and '#' in props.get('argument', '#timecode#'):
        raise ValueError('frame-dependent text')
    if props.get('html') or any(re.search(r'#(?:localtime|gmtime)|<[a-z!/]', props.get(k, ''), re.I)
                                for k in ('argument', 'text', 'markup')):
        raise ValueError('dynamic or styled text')
    marks = []
    for key, raw in props.items():
        value = raw.strip()
        if (not value or key.startswith(('meta.', 'shotcut:', 'letitedit_ai:'))
                or key in ('mlt_service', 'argument', 'text')):
            continue
        if key in ('family', 'font', 'fontfamily', 'av.font') and not FILE_END.search(value):
            faces = (fonts.family(value) or {}).get('faces')
            if not faces:
                raise ValueError('unresolved font')
            marks.append([key, font_env.ensure(), [read(Path(face['path'])) for face in faces]])
            continue
        if key == 'resource':
            if service in GENERATORS or node.tag == 'transition' and WIPE.fullmatch(value):
                continue
            if service == 'timewarp':
                value = re.sub(r'^-?[\d.]+:', '', value)
        if not (FILE_PROPERTY.search(key) or FILE_END.search(value) or os.path.isabs(value)):
            continue
        path = folder / value
        suffix = path.suffix.lower()
        if suffix in INDIRECT or '://' in value or '%' in value:
            raise ValueError('indirect resource')
        # Only typed, non-media properties may read a plain data file without a media header.
        data = (node.tag == 'transition' and suffix == '.pgm'       # a wipe's shape
                or key.endswith('fontfile') and suffix in ('.ttf', '.otf', '.ttc')
                or 'lut' in service and key in ('av.file', 'file', 'lut') and suffix in ('.cube', '.3dl', '.dat', '.m3d'))
        marks.append([key, read(path, not data)])
    return marks


def _scopes(timeline):
    """[(element, first frame, end, sound only)] of what the timeline plays: each clip and its effects where they are
    drawn. What lies only in the project's bin or on no track is in none of them."""
    found, seen = [], set()

    def place(node, start, end, offset, sound_only):
        if node.tag == 'filter' and offset is not None:
            first = tm.clock_to_frames(node.get('in'), timeline.fps) or 0
            last = tm.clock_to_frames(node.get('out'), timeline.fps)
            if last and last >= first:
                start, end = max(start, offset + first), min(end, offset + last + 1)
        if start >= end or (node, start, end, sound_only) in seen:
            return
        seen.add((node, start, end, sound_only))
        found.append((node, start, end, sound_only))
        inside = timeline.elements.get(node.get('producer')) if node.tag in ('entry', 'track') else None
        for child in ([] if inside is None else [inside]) + [e for e in node if e.tag not in ('property', 'profile')]:
            place(child, start, end, offset if child.tag == 'filter' else None, sound_only)

    for track in timeline.tracks:
        sound_only = track.kind == 'audio'
        for item in track.items:
            # Producer filter times are in source frames. Do not assume that mapping for timewarps, transitions or
            # cut filters on a trimmed source.
            plain = item.elem is not None and item.elem.tag in ('producer', 'chain') and item.speed == 1
            if item.elem is not None:
                place(item.elem, item.start, item.end, item.start - item.in_ if plain else None, sound_only)
            for effect in item.entry if item.entry is not None else ():
                if effect.tag != 'property':
                    place(effect, item.start, item.end, None, sound_only)
        for effect in track.elem.findall('filter'):
            place(effect, 0, timeline.frames, None, sound_only)
    for effect in [*timeline.main.findall('filter'), *timeline.main.findall('transition')]:
        place(effect, 0, timeline.frames, 0, False)
    return found


def _engine(app, files):
    from letitedit.timeline import chunk_cache
    engines = {host.app_program(name, app) for name in ('melt', 'ffmpeg', 'ffprobe')}
    engines.update(p for p in (app / 'bin' / name for name in ('melt', 'ffmpeg', 'ffprobe')) if p.is_file())
    for group in host.engine_files(app):
        engines.update(group)
    # A replaced filter or codec can have the same size and timestamp as the previous build.
    binaries = {path.resolve(strict=True) for path in engines}
    return _hash([VERSION, chunk_cache.renderer_signature(app), [files.mark(p, whole=True) for p in sorted(binaries)]])


class RenderInputs:
    """One worker pass over the files and effects in use, shared by the whole-file, picture and sound keys."""

    def __init__(self, timeline, app, files=None):
        self.parts = []      # (first frame, end, only heard, only seen, the mark; None: can't be told apart)
        files = files or Files()
        try:
            self.engine = _engine(app, files)
            folder = Path(timeline.root.get('root') or timeline.path.resolve().parent)
            for node, start, end, heard in _scopes(timeline):
                seen = tm.props(node).get('mlt_service') in TITLES
                try:
                    marks = _node_inputs(node, folder, files.mark)
                except InterruptedError:
                    raise
                except Exception:  # noqa: BLE001 - uncertainty only invalidates the affected ranges
                    self.parts.append((start, end, heard, seen, None))
                else:
                    if marks:
                        self.parts.append((start, end, heard, seen, _hash(marks)))
            listed = {track.elem for track in timeline.tracks}
            for track in timeline.main.findall('track'):     # a track range_fingerprint doesn't read
                if track.get('producer') != 'background' and timeline.elements.get(track.get('producer')) not in listed:
                    self.parts.append((0, timeline.frames, False, False, None))
        except InterruptedError:
            raise
        except Exception:  # noqa: BLE001 - a cache miss must not prevent rendering
            self.engine = None

    def signature(self, a=None, b=None, sound=False):
        """The key of frames [a, b)'s pictures (sound: of their sound; no range: of the whole video), or None when
        something in them can't be told apart from one export to the next."""
        relevant = [key for start, end, heard, seen, key in self.parts
                    if a is None or (start < b and end > a and not (seen if sound else heard))]
        if not self.engine or None in relevant:
            return None
        # The engine and the input files only: the timeline's range key places every effect against the piece
        # (timeline_model.range_fingerprint, #232), so a piece moved by an edit elsewhere can still be reused.
        return _hash([self.engine, relevant])


def proposal(spec):
    """Cheap shortlist for disk budgeting at submit. Never authorizes copying."""
    return _hash([VERSION, spec.get('source_sha256'), hashlib.sha256(Path(spec['snapshot']).read_bytes()).hexdigest(),
                  {k: spec.get(k) for k in SETTINGS}])


def fingerprint(spec, app, inputs=None, files=None):
    """Hash the exact queued timeline and effective options. Only the worker reads media."""
    try:
        inputs = inputs or RenderInputs(tm.load(spec['snapshot']), app, files)
        signature = inputs.signature()
        if not signature:
            return None
        if spec.get('before_strip'):
            original = tm.load(spec['before_strip'])
            original.root.set('root', str(Path(spec['project']).resolve().parent))
            song = RenderInputs(original, app, files).signature()
            if not song:
                return None
            signature = _hash([signature, song])
        return _hash([proposal(spec), signature])
    except InterruptedError:
        raise
    except Exception:  # noqa: BLE001 - an inaccessible font, source or engine must never prevent an export
        return None


def find(spec, jobs, *, shortlist=False):
    """Look only at this project's own finished jobs. The job cache owns their receipts and evicts them together."""
    checks = spec.get('preexport_checks') or {}
    if (not spec.get('proposal') or not checks.get('checked') or checks.get('unavailable')
            or spec.get('measure_mix') or (not shortlist and not spec.get('fingerprint'))):
        return None
    try:
        from letitedit.timeline import export_checks
        from letitedit.timeline.render_queue import _read
        for row, _ in reversed(export_checks.kept_exports(spec['project'])):
            job = row.get('job_id')
            if not job or not re.fullmatch(r'\d{8}-\d{6}-[0-9a-f]{6}', job):
                continue
            status = _read(jobs / job / 'status.json', {})
            receipt = status.get('receipt') or {}
            if (status.get('state') != 'done' or receipt.get('pictures_verified') is not True
                    or (not shortlist and receipt.get('fingerprint') != spec['fingerprint'])):
                continue
            result = status['result']
            if result['technical_checks']['full_decode_passed'] is not True:
                continue
            previous = _read(jobs / job / 'spec.json', {})
            if (previous.get('proposal') != spec['proposal']
                    or previous.get('fingerprint') != receipt.get('fingerprint')):
                continue
            try:
                if stamp(Path(result['output'])) == receipt['stamp']:
                    return {'job_id': job, 'result': result, 'receipt': receipt}
            except OSError:
                continue
    except Exception:  # noqa: BLE001 - an incomplete or damaged record is a miss
        pass
    return None


def copy_digest(source, target, cancelled):
    """Check the bytes as they pass through, without an extra read or a second decode."""
    digest = hashlib.sha256()
    with source.open('rb') as src:
        while block := src.read(1024 * 1024):
            if cancelled():
                raise InterruptedError('Cancelled')
            digest.update(block)
            target.write(block)
    return digest.hexdigest()
