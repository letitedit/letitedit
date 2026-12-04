"""Project speaker identities live on spoken lines in the log, in source seconds."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from difflib import SequenceMatcher
import json
import hashlib
import math
import os
from pathlib import Path
import re
import time

from letitedit.core import paths


def _read(path):
    try:
        value = json.loads(path.read_text(encoding='utf-8-sig'))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, UnicodeError):
        return {}


def cached(file):
    """Read the speakers tool's last assignment. Never analyze a source to fill the log."""
    root = Path(os.environ.get('LETITEDIT_CACHE') or Path(paths.install_root())/'cache')/'index'/'speakers'
    if not root.is_dir():
        return {}
    try:
        key = paths.media_content_key(file)
    except (OSError, ValueError):
        return {}
    data = _read(root/(key+'.json'))
    turns = []
    for row in data.get('segments', []):
        if isinstance(row, list) and len(row) >= 3:
            turns.append(row[4] if len(row) > 4 and isinstance(row[4], dict) else
                         dict(start=row[0], end=row[1], id=row[2], sure=False, reasons=['legacy model score only']))
    return {'turns':turns, 'words':data.get('words', [])}


def _number(x):
    try:
        v = float(x)
        return v if math.isfinite(v) and v >= 0 else None
    except (TypeError, ValueError):
        return None


def _range(a, b):
    a, b = _number(a), _number(b)
    return (a, b) if a is not None and b is not None and a < b else None


def _lines(log, base):
    files = defaultdict(set)
    for source in log.get('files', []) if isinstance(log.get('files'),list) else []:
        path = source.get('file') if isinstance(source,dict) else source
        if isinstance(path,str) and Path(path).parent != Path('.'):
            files[os.path.normcase(Path(path).name)].add(os.path.normpath(str(base/path)))
    for segment in log.get('segments', []) if isinstance(log.get('segments'),list) else []:
        if not isinstance(segment, dict) or not isinstance(segment.get('file'), str) or not segment['file']:
            continue
        file = os.path.normpath(str(base / segment['file']))
        if Path(segment['file']).parent == Path('.'):
            candidates = files.get(os.path.normcase(segment['file']),set())
            if len(candidates)>1:
                continue
            if candidates:
                file = next(iter(candidates))
        for line in segment['lines'] if isinstance(segment.get('lines'),list) else ():
            if isinstance(line, dict):
                yield file, line


def _tokens(text):
    return re.findall(r"[\w']+", str(text).lower().replace('’', "'"))


def _bounds(line, words):
    entry = line.get('speaker')
    if isinstance(entry, dict) and entry.get('by')=='checked' and ('from' in entry or 'to' in entry):
        return _range(entry.get('from'), entry.get('to'))
    start = _number(line.get('t', line.get('start', line.get('from'))))
    explicit = _range(start, line.get('end', line.get('to')))
    if explicit:
        return explicit
    if isinstance(entry,dict) and start is not None and _range(entry.get('from'),entry.get('to')):
        if abs(float(entry['from'])-start) <= .75:
            return _range(entry['from'],entry['to'])
    if start is None:
        return None
    # A log timestamp is a locator, not the duration of the line. Match the complete quote once nearby.
    wanted = _tokens(line.get('text') or '')
    matches = []
    for i, w in enumerate(words):
        if not wanted or abs(w['s']-start) > .75:
            continue
        said = []
        for word in words[i:i+len(wanted)+1]:
            said.extend(_tokens(word['w']))
            if said == wanted:
                matches.append((w['s'], word['e']))
                break
            if said != wanted[:len(said)]:
                break
    if matches or not wanted:
        return matches[0] if len(matches) == 1 else None
    return _aligned(wanted, start, words)


def _sentence_starts(line, bounds, words):
    """Where the quotation starts a new sentence, as starts of the words said: its own punctuation, for words without any."""
    tokens = [(t, w['s']) for w in words if bounds[0] <= (w['s']+w['e'])/2 < bounds[1] for t in _tokens(w['w'])]
    text, starts, n = str(line.get('text') or ''), set(), 0
    for sentence in re.split(r'(?<=[.?!…])\W*\s', text):
        starts.add(n)
        n += len(_tokens(sentence))
    out = set()
    for block in SequenceMatcher(None, _tokens(text), [t for t, _ in tokens], autojunk=False).get_matching_blocks():
        out |= {tokens[block.b+s-block.a][1] for s in starts if s and block.a <= s < block.a+block.size}
    return out


def _aligned(wanted, start, words):
    """The words a quotation that leaves some out (or spells one its own way) runs from and to, or None: most of it has
    to be there in order, its first and last words among them."""
    tokens = [(t, w) for w in words if start-.75 <= w['s'] <= start+4+len(wanted)*.8 for t in _tokens(w['w'])]
    blocks = [b for b in SequenceMatcher(None, wanted, [t for t, _ in tokens], autojunk=False).get_matching_blocks() if b.size]
    if sum(b.size for b in blocks) < max(3, .8*len(wanted)) or blocks[0].a or blocks[-1].a+blocks[-1].size != len(wanted):
        return None
    first, last = tokens[blocks[0].b][1], tokens[blocks[-1].b+blocks[-1].size-1][1]
    return (first['s'], last['e']) if first['s'] <= start+.75 else None


# A turn is measured as a whole, and a turn can hold two people who leave no pause between them. Its voice counts for
# a line only when most of the turn is that line.
TURN_SHARE = .6
EDGE_S = .05


def _measurement(data, a, b):
    near = [r for r in data.get('turns', []) if r['start'] < b and r['end'] > a]
    rows = [r for r in near if min(b, r['end'])-max(a, r['start']) > EDGE_S] or near
    ids = {r['id'] for r in rows if r.get('id')}
    reasons = sorted({reason for r in rows for reason in r.get('reasons', [])})
    words = [w for w in data.get('words', []) if a <= (w['s']+w['e'])/2 < b]
    intervals = [(max(a, w['s']), min(b, w['e'])) for w in words] or [(a,b)]
    for x, y in intervals:
        edge = x
        for row in near:
            if row['start'] <= edge+.015:
                edge = max(edge, row['end'])
        if edge < y-.015:
            reasons.append('speech outside measured turns')
            break
    if any(min(b, r['end'])-max(a, r['start']) < TURN_SHARE*(r['end']-r['start']) for r in rows):
        reasons.append('a measured turn is mostly outside the line')
    if len(ids) != 1:
        reasons.append('speaker changes inside line' if ids else 'no measured voice')
    sure = len(ids) == 1 and not reasons and all(r.get('sure') for r in rows)
    return dict(id=next(iter(ids)) if len(ids)==1 else None, sure=sure, reasons=reasons, voices=sorted(ids))


def _checked(entry, bounds):
    evidence = entry.get('evidence')
    frames = evidence.get('frames') if isinstance(evidence, dict) else None
    if (not bounds or not isinstance(entry.get('id'), str) or not entry['id'].strip()
            or not isinstance(frames, list) or not frames or not str(evidence.get('observation') or '').strip()
            or any(_number(f) is None or not bounds[0] <= float(f) <= bounds[1] for f in frames)):
        raise ValueError('A checked speaker needs an id, source from/to, evidence.frames in that range '
                         'and evidence.observation describing what those frames show.')
    return evidence


WAIT_S = 30     # a log write never waits longer than this behind a render
LINES_S = 60    # nor measures longer than this: what is left keeps the turns, and the next write goes on from there


def measure_lines(log, project):
    """{(file, from, to): measurement} of the log's lines, each from its own sound (speaker_lines), for files that
    letitedit_speakers measured. What can't be measured now (no sound, the PC is busy, more than a log write's time) is
    left out."""
    from letitedit.core import render_lock
    until = time.monotonic()+LINES_S
    lines = list(_lines(log, Path(project).absolute().parent))
    out = {}
    for file in dict.fromkeys(f for f, _ in lines):
        data = cached(file)
        if len({r.get('id') for r in data.get('turns', []) if r.get('sure')}) < 2 or not os.path.isfile(file):
            continue
        words, ranges, breaks = data.get('words', []), set(), set()
        for other, line in lines:
            bounds = _bounds(line, words) if other == file else None
            if bounds:
                ranges.add(bounds)
                breaks |= _sentence_starts(line, bounds, words)
        ranges = sorted(ranges)
        try:
            from letitedit.footage import speaker_lines
            for bounds, row in zip(ranges, speaker_lines.measure(file, ranges, WAIT_S, breaks, until) or ()):
                if row:
                    out[file, *bounds] = row
        except render_lock.Busy:        # the other files would wait for the same PC
            break
        except Exception:  # noqa: BLE001 - the turns' own measurement stands in, and the next log write tries again
            continue
    return out


def fill(log, project, previous=None, measured=None):
    """Resolve line bounds, then write measurements and checked corrections without mutating the footage cache."""
    base = Path(project).absolute().parent
    own = measure_lines(log, project) if measured is None else measured
    saved = {}
    for file, line in _lines(previous or {}, base):
        sp = line.get('speaker')
        if isinstance(sp, dict) and isinstance(sp.get('measurement'), dict):
            saved[file, *(_range(sp.get('from'), sp.get('to')) or (None, None))] = sp
    sources = {}
    for file, line in _lines(log, base):
        if file not in sources:
            sources[file] = cached(file)
        data = sources[file]
        entry = line.get('speaker')
        checked = isinstance(entry, dict) and entry.get('by') == 'checked'
        bounds = _bounds(line, data.get('words', []))
        evidence = _checked(entry, bounds) if checked else None
        if not bounds:
            if data.get('turns') and not checked:
                line['speaker'] = dict(id=None, by='measured', sure=False, contradiction=False,
                                       evidence={'reason':'no unique source range for the spoken line'})
            continue
        a, b = bounds
        prior = saved.get((file,a,b), {})
        if not checked and prior.get('by') == 'checked':
            entry = prior
            evidence = _checked(prior, bounds)
            checked = True
        ranged = own.get((file, a, b))
        measured = ({k: ranged[k] for k in ('id','sure','reasons','voices')} if ranged
                    else _measurement(data, a, b) if data.get('turns') else prior.get('measurement'))
        if not measured and not checked:
            continue        # nothing was measured here, so there is no record to write
        measured = measured or dict(id=None, sure=False, reasons=['no measured voice'], voices=[])
        speaker = entry['id'] if checked else measured['id']
        conflict = bool(checked and measured['sure'] and measured['id'] != speaker)
        mixed = len(measured.get('voices') or ()) > 1
        line['speaker'] = {'id':speaker, 'from':a, 'to':b, 'by':'checked' if checked else 'measured',
                           'sure':not (mixed or conflict) and (checked or measured['sure']), 'contradiction':conflict,
                           'evidence':evidence if checked else {'source':'voice turns'},
                           'measurement':measured}
        if ranged and not checked and len(ranged['parts']) > 1 and measured['voices']:
            # each piece of the line says who, or why not
            line['speaker']['parts'] = [{k: part[k] for k in ('from','to','text','id','sure','reasons')}
                                        for part in ranged['parts']]
    return log


class Record:
    """Index a saved log by full source path. Every consumer resolves overlapping records the same way."""
    def __init__(self, log, project):
        self.base = Path(project).absolute().parent
        self.by_file = defaultdict(list)
        self.names = {}
        for key, value in (log.get('speakers') or {}).items() if isinstance(log.get('speakers'), dict) else ():
            name = value.get('label') if isinstance(value, dict) else value
            if isinstance(name, str) and re.fullmatch(r'[\w -]{1,40}', name):
                self.names[key] = name
        for file, line in _lines(log, self.base):
            sp = line.get('speaker')
            if not isinstance(sp, dict) or sp.get('by') not in ('measured','checked'):
                continue
            bounds = _range(sp.get('from'), sp.get('to'))
            if not bounds or not isinstance(sp.get('id'), (str,type(None))):
                continue
            measured = sp.get('measurement') if isinstance(sp.get('measurement'),dict) else {}
            conflict = bool(sp.get('by')=='checked' and measured.get('sure') is True and measured.get('id') != sp.get('id'))
            sure = bool(sp.get('id') and measured.get('id')==sp['id'] and measured.get('sure') is True)
            if sp['by']=='checked':
                try:
                    _checked(sp,bounds)
                    sure = not conflict
                except ValueError:
                    sure = False
            row = dict(sp, text=line.get('text',''), sure=sure and sp.get('sure') is True,
                       contradiction=conflict, measurement=measured)
            row['from'],row['to'] = bounds
            self.by_file[os.path.normcase(file)] += self._parts(row) or [row]
        self.indices = {}
        for file, lines in self.by_file.items():
            lines.sort(key=lambda s: s['from'])
            end = 0.
            ends = []
            for sp in lines:
                end = max(end, sp['to'])
                ends.append(end)
            self.indices[file] = ([sp['from'] for sp in lines], ends)

    @staticmethod
    def _parts(row):
        """The measured pieces of a line, as lines of their own."""
        parts = row.pop('parts', None)
        if row['by'] != 'measured' or not isinstance(parts, list):
            return []
        out = []
        for part in parts:
            bounds = _range(part.get('from'), part.get('to')) if isinstance(part, dict) else None
            if not bounds or not isinstance(part.get('id'), (str, type(None))):
                return []
            sure = bool(part.get('id') and part.get('sure') is True)
            out.append(dict(row, id=part.get('id'), sure=sure, contradiction=False, text=str(part.get('text') or ''),
                            measurement=dict(id=part.get('id'), sure=sure), **{'from':bounds[0],'to':bounds[1]}))
        return out

    def lookup(self, file, a, b):
        key = self.key(file)
        if key not in self.indices or not _range(a, b):
            return None
        starts, ends = self.indices[key]
        rows = [r for r in self.by_file[key][bisect_right(ends,a):bisect_left(starts,b)] if r['to'] > a]
        if not rows:
            return None
        ids = {r.get('id') for r in rows}
        full = next((r for r in rows if r['from'] <= a and r['to'] >= b), None)
        if full and len(ids)==1 and all(r.get('sure') for r in rows):
            return full
        if len(rows)==1 and full:
            return full
        return dict(id=next(iter(ids)) if len(ids)==1 else None, sure=False,
                    contradiction=any(r.get('contradiction') for r in rows), reason='partial or overlapping lines')

    def key(self, file):
        return os.path.normcase(os.path.normpath(str(self.base / file)))


def log_path(project):
    project = Path(project)
    for suffix in ('.letitedit','.shotcut'):
        side = project.with_suffix(suffix)/'log.json'
        if side.is_file():
            return side
    return project.parent/'log.json'


def load(project):
    return Record(_read(log_path(project)), project) if project else Record({}, '.')


FEED_PROP = 'letitedit_ai:caption_speakers'


def _cue_key(start, end, text):
    from letitedit.timeline.edit_script_base import to_seconds
    digest = hashlib.sha256(str(text).strip().encode()).hexdigest()[:20]
    return f'{round(to_seconds(start)*1000)}/{round(to_seconds(end)*1000)}/{digest}'


def feed_metadata(cues):
    out = {}
    for cue in cues:
        data = {k:cue[k] for k in ('speaker_ids','word_speakers','style_speaker') if cue.get(k)}
        if data:
            out[_cue_key(cue['start'], cue['end'], cue['text'])] = data
    return out


def caption_property(captions):
    feeds = {}
    for feed in captions or []:
        metadata = feed_metadata(feed['cues'])
        if metadata:
            feeds[feed['track']] = metadata
    return json.dumps(feeds, sort_keys=True, separators=(',', ':')) if feeds else None


def cue_metadata(metadata, start, end, text):
    data = metadata.get(_cue_key(start,end,text)) if isinstance(metadata, dict) else None
    if not isinstance(data, dict):
        return {}
    result = {}
    ids = data.get('speaker_ids')
    if isinstance(ids, list) and all(isinstance(s, str) for s in ids):
        result['speaker_ids'] = ids
    words = data.get('word_speakers')
    if isinstance(words, list) and all(s is None or isinstance(s, str) for s in words):
        result['word_speakers'] = words
    if isinstance(data.get('style_speaker'), str):
        result['style_speaker'] = data['style_speaker']
    return result


def read_feed(raw):
    try:
        data = json.loads(raw or '{}')
    except (ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}
