"""Compare timed, editable caption text with speech evidence already collected for the review."""
from __future__ import annotations

import json
import os
import re
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path

from letitedit.review import brief_check, review_order
from letitedit.timeline import timeline_model as tm
from letitedit.timeline.edit_script import to_seconds
from letitedit.timeline.timeline_speech import style_fixes


@dataclass(frozen=True)
class Caption:
    start: float
    end: float
    text: str
    item: str
    word_times: tuple = ()
    colour: tuple = ()
    style_speaker: str = ''
    speaker_ids: tuple = ()
    intervals: tuple = ()


def _colour(*values, native=False):
    """Canonical opaque RGB. MLT puts alpha first and graphics put it last."""
    out = []
    for value in values:
        if value is None:
            continue
        s = str(value).lower()
        if re.fullmatch(r'#[0-9a-f]{3}', s):
            s = '#' + ''.join(c*2 for c in s[1:])
        if re.fullmatch(r'#[0-9a-f]{8}', s):
            alpha = s[1:3] if native else s[-2:]
            if alpha != 'ff':
                return ()
            s = '#' + s[3:] if native else s[:7]
        if not re.fullmatch(r'#[0-9a-f]{6}', s):
            return ()
        if s not in out:
            out.append(s)
    return tuple(out)


def _object(raw):
    try:
        obj = json.loads(raw or '{}')
        return obj if isinstance(obj, dict) else {}
    except (TypeError, ValueError):
        return {}


def _ass_lines(script):
    fields = 'layer start end style name marginl marginr marginv effect text'.split()
    events = '[' not in script or '[Events]' not in script
    for line in script.splitlines():
        if line.startswith('['):
            events = line.strip().casefold() == '[events]'
        elif events and line.lower().startswith('format:'):
            fields = [s.strip().lower() for s in line.partition(':')[2].split(',')]
        elif events and line.lower().startswith('dialogue:') and fields[-1:] == ['text']:
            row = dict(zip(fields, line.partition(':')[2].strip().split(',', len(fields)-1)))
            try:
                a, b = to_seconds(row['start']), to_seconds(row['end'])
                text = re.sub(r'\{[^}]*\}', '', row['text'])
            except (KeyError, ValueError):
                continue
            if not re.search(r'\\p[1-9]|\\alpha|\\1a', row['text']):  # vector drawing or custom visibility
                yield a, b, re.sub(r'\\[Nnh]', ' ', text)


def _item_captions(track, item, fps):
    props = tm.props(item.elem)
    name = f"{track.name} / {props.get('letitedit_ai:id') or item.producer_id}"
    start, end = item.start/fps, item.end/fps
    offset = start - item.in_/fps
    graphic = _object(props.get('letitedit_ai:graphic'))
    params = graphic.get('params') or {}
    if graphic.get('file') and Path(graphic['file']).name != Path(item.resource).name:
        return
    if graphic.get('template') == 'word_captions':
        words = []
        for w in params.get('words') or ():
            if not isinstance(w, (list, tuple)) or len(w) < 3:
                continue
            a, b = offset + float(w[1]), offset + float(w[2])
            if b > start and a < end and b > a:
                words.append((max(start, a), min(end, b), str(w[0]).strip()))
        if words:
            times = tuple(a for a, _, word in words for _ in brief_check.words(word))
            style = params.get('style', 'pop')
            highlight = params.get('highlight', 'accent') if style in ('pop','karaoke','highlight','bounce') else None
            colour = (_colour(params.get('fill', 'light'), highlight)
                      if params.get('blend', 'normal') == 'normal' else ())
            yield Caption(words[0][0], words[-1][1], ' '.join(w[2] for w in words), name, times,
                          colour, params.get('style_speaker') or '',
                          tuple(params.get('speaker_ids') or ()), tuple((a,b) for a,b,_ in words))
        return
    made = _object(props.get('letitedit_ai:made'))
    if made.get('kind') == 'ass':
        for a, b, text in _ass_lines(made.get('script') or ''):
            a, b = max(start, offset+a), min(end, offset+b)
            if a < b and text.strip():
                yield Caption(a, b, text, name)
        return
    if review_order.CAPTION_TRACK.search(track.name):
        from letitedit.review.review_bundle import _custom_graphic_text
        text = (_custom_graphic_text(graphic.get('code')) if graphic.get('template') == 'custom'
                else params.get('text'))
        if isinstance(text, str) and text.strip():
            yield Caption(start, end, text, name)
        for f in item.filters:
            fp = f['props']
            if f['service'] == 'dynamictext' and fp.get('disable') != '1' and fp.get('argument'):
                yield Caption(start, end, fp['argument'], name)


def read_captions(timeline):
    rows, unread = [], 0
    if timeline is None:
        return rows, unread
    burned = {f.get('feed', 'Subtitles') for f in timeline.burn_filters if f.get('disable') != '1'}
    from letitedit.timeline import speaker_record
    feeds = {}
    if getattr(timeline, 'main', None) is not None:
        feeds = speaker_record.read_feed(tm.props(timeline.main).get(speaker_record.FEED_PROP))
    for feed in sorted(burned):
        burns = [f for f in timeline.burn_filters if f.get('feed','Subtitles') == feed
                 and f.get('disable') != '1' and f.get('letitedit_ai:role') != 'shadow']
        colour = _colour(burns[0].get('fgcolour'), native=True) if len(burns)==1 else ()
        for i, (a, b, text) in enumerate(timeline.subtitle_feeds.get(feed, []), 1):
            meta = speaker_record.cue_metadata(feeds.get(feed),a,b,text)
            rows.append(Caption(a, b, text, f'{feed} cue {i}', colour=colour,
                                style_speaker=meta.get('style_speaker') or '', speaker_ids=tuple(meta.get('speaker_ids') or ())))
    for track in timeline.video_tracks():
        if track.hide in ('both', 'video'):
            continue
        for item in track.items:
            if item.elem is None or item.speed != 1:
                continue
            try:
                lines = list(_item_captions(track, item, timeline.fps))
                rows.extend(lines)
                if not lines and review_order.CAPTION_TRACK.search(track.name):
                    unread += 1
            except (TypeError, ValueError, AttributeError):
                unread += 1
    plain = []
    for c in rows:
        m = re.match(r"^\s*(?:\[[\w -]{1,32}\]|[\w -]{1,32}:)\s+(.+)$", c.text, re.S)  # a speaker's label isn't said
        plain.append(replace(c, text=m[1], word_times=()) if m else c)
    return sorted(plain, key=lambda c: (c.start, c.end)), unread


def _dict(value):
    return value if isinstance(value, dict) else {}


def _list(value):
    return value if isinstance(value, list) else []


def _quotes(plan, brief):
    lines = [plan.get('payoff_line'), _dict(_dict(plan.get('deliverables')).get('short')).get('payoff_line')]
    for req in _list(brief.get('required_lines')):
        lines.append(req.get('line') if isinstance(req, dict) else req)
    for section in (brief, plan):
        for key in ('opening', 'ending'):
            moment = section.get(key)
            if isinstance(moment, dict):
                lines.append(moment.get('line'))
        for row in _list(section.get('beats')):
            if isinstance(row, dict):
                lines.append(row.get('line'))
                decision = row.get('visual_decision')
                if isinstance(decision, dict):
                    lines.append(decision.get('line'))
    for key in ('must_keep', 'required_moments'):
        for row in _list(brief.get(key)):
            if isinstance(row, dict):
                lines.append(row.get('line'))
            elif isinstance(row, str) and row[:1] in ('"', '“') and row[-1:] in ('"', '”'):
                lines.append(row)
    return [brief_check.words(s) for s in lines if isinstance(s, str) and s.strip()]


def _checked_editing_words(said, plan):
    """Apply an explicit transcript correction only to its source file, word and source time."""
    by_file = {}
    for correction in _list(plan.get('transcript_corrections')):
        if not isinstance(correction, dict) or not all(isinstance(correction.get(k), str)
                                                     for k in ('source', 'raw', 'intended')):
            continue
        try:
            at = float(correction['at'])
        except (TypeError, ValueError, KeyError):
            continue
        key = Path(correction['source']), tuple(brief_check.words(correction['raw']))
        by_file.setdefault(key, []).append((at, correction['intended']))
    if not by_file:
        return said
    result = []
    for w in said or []:
        if w.get('file') and 'source_start' in w and 'source_end' in w:
            candidates = by_file.get((Path(w['file']), tuple(brief_check.words(w['w']))), [])
            replacements = {value for at, value in candidates if w['source_start'] <= at <= w['source_end']}
            if len(replacements) == 1:
                w = dict(w, w=replacements.pop())
        result.append(w)
    return result


def _tokens(text):
    """Keep original spelling for names alongside the brief check's number and word normalisation."""
    return [(word, raw) for raw in str(text).split() for word in brief_check.words(raw)]


# Casual and spoken forms of one word, and the regional spellings no letter rule covers.
ONE_WORD = {'ya': 'you', 'ur': 'your', 'ok': 'okay', 'cuz': 'because', 'cos': 'because', 'coz': 'because',
            'cause': 'because', 'til': 'until', 'till': 'until', 'em': 'them', 'bout': 'about', 'round': 'around',
            'luv': 'love', 'lite': 'light', 'nite': 'night', 'thru': 'through', 'da': 'the', 'dat': 'that',
            'dis': 'this', 'wut': 'what', 'wat': 'what', 'yep': 'yes', 'yup': 'yes', 'yeah': 'yes', 'yea': 'yes',
            'nah': 'no', 'nope': 'no', 'gonna': 'going', 'fam': 'family', 'vid': 'video', 'pic': 'picture',
            'mum': 'mom', 'mummy': 'mommy', 'donut': 'doughnut', 'pyjamas': 'pajamas', 'sceptical': 'skeptical',
            'tyre': 'tire', 'tyres': 'tires', 'mould': 'mold', 'cosy': 'cozy', 'kerb': 'curb', 'cheque': 'check',
            'artefact': 'artifact', 'aeroplane': 'airplane', 'axe': 'ax'}


def _spelling(s):
    s = ''.join(c for c in unicodedata.normalize('NFKD', s.casefold()) if not unicodedata.combining(c))
    s = re.sub('([aou])e', r'\1', ONE_WORD.get(s, s))      # an umlaut written out
    s = re.sub(r'(.)\1{2,}', r'\1', s)
    for old, new in [('our', 'or'), ('isation', 'ization'), ('ise', 'ize'), ('grey', 'gray'),
                     ('centre', 'center'), ('theatre', 'theater'), ('ogue', 'og')]:
        s = s.replace(old, new)
    return s


def _ordinary(left, right):
    # A colour, casing, punctuation, number, name, censoring or colloquial spelling cannot prove a different word.
    for word, raw in (left, right):
        if not word.isalpha() or not raw.strip('.,!?“”"').islower() or len(word) < 2:
            return False
    a, b = left[0], right[0]
    if any(w.isascii() and not re.search('[aeiouy]', w) for w in (a, b)):   # an abbreviation, or letters left out
        return False
    if _spelling(a) == _spelling(b) or a.rstrip('g') == b.rstrip('g'):
        return False
    stem = len(os.path.commonprefix([a, b]))
    return stem < 3 or min(len(a), len(b)) - stem > 2 or max(len(a), len(b)) - stem > 4  # one word's two endings


def _windows(rows, size):
    for i in range(len(rows)-size+1):
        yield rows[i:i+size]


def _contains(tokens, phrase):
    return any(w == phrase for w in _windows(tokens, len(phrase)))


def _replacement(context, at, heard):
    """The spoken word standing where a drawn one is, placed by at least two matching neighbours: (phrase, word, whether
    words match on both sides). Several possible spoken words are ambiguous."""
    before, after = context[max(0, at-2):at], context[at+1:at+3]
    if len(before) + len(after) < 2:
        return None
    alternatives = set()
    for phrase in _windows(heard, len(before)+1+len(after)):
        tokens = [t[0] for t in phrase]
        if tokens[:len(before)] == before and tokens[len(before)+1:] == after:
            alternatives.add((tuple(tokens), phrase[len(before)]))
    if len(alternatives) == 1:
        phrase, right = alternatives.pop()
        return list(phrase), right, bool(before and after)
    return None


def _context(captions, index, tokenized):
    """Adjacent short graphics often draw a single spoken phrase in several pieces."""
    c = captions[index]
    a, b = c.start, c.end
    before, after = [], []
    for j in range(index-1, -1, -1):
        prev = captions[j]
        if not -.04 <= a-prev.end <= .35 or len(before) >= 2:
            break
        before = tokenized[j] + before
        a = prev.start
    for j in range(index+1, len(captions)):
        following = captions[j]
        if not -.04 <= following.start-b <= .35 or len(after) >= 2:
            break
        after += tokenized[j]
        b = following.end
    return before[-2:], after[:2], a, b


def _coverage(state, detail):
    return {'state': state, 'detail': detail}


def compare_words(captions, cues, said, *, plan=None, brief=None, deaf=None, look_fixes=None):
    from letitedit.review.review_bundle import _finding
    plan, brief = _dict(plan), _dict(brief)
    settings = _dict(brief.get('captions'))
    if settings.get('translation') or settings.get('translated') or settings.get('verbatim') is False:
        return [], _coverage('not done', 'caption wording is intentionally adapted')
    quotes = _quotes(plan, brief)
    speech = brief_check.speech_cues(cues)
    if not captions or not speech or (deaf and deaf.get('whole')):
        return [], _coverage('not done', 'no readable drawn captions or checked speech')
    said = _checked_editing_words(said, plan)
    confident = brief_check.said_cues(said)
    all_words = brief_check.said_cues(said, least=0)
    fixes = {**(look_fixes or {}), **style_fixes({'captions': settings})}
    corrections = {word for written in fixes.values() for word in brief_check.words(written)}
    findings, checked = [], 0
    tokenized = [_tokens(c.text) for c in captions]
    total = sum(len(tokens) for tokens in tokenized)
    for index, c in enumerate(captions):
        if deaf and brief_check._inside((c.start, c.end), deaf.get('unheard')):
            continue
        near = [(a, b, text) for a, b, text in speech if a < c.end and b > c.start]
        if not near or re.search(r'[*#•]|<[^>]+>|\[[^]]+\]', c.text):
            continue
        before, after, start, end = _context(captions, index, tokenized)
        drawn = tokenized[index]
        context = [t[0] for t in before + drawn + after]
        heard = _tokens(' '.join(t for a, b, t in speech if a < end and b > start))
        raw = [w for a, b, t in all_words if a < end+.15 and b > start-.15 for w in brief_check.words(t)]
        sure = [w for a, b, t in confident if a < end+.15 and b > start-.15 for w in brief_check.words(t)]
        local = [t[0] for t in heard]
        quoted_here = [q for q in quotes if any(_contains(local, window) for window in _windows(q, 3))]
        for i, token in enumerate(drawn):
            wrong = token[0]
            if not raw and not quoted_here:
                continue
            if wrong in local:
                checked += 1
                continue
            replacement = _replacement([t[0] for t in drawn], i, heard)
            if replacement is None:
                replacement = _replacement(context, len(before)+i, heard)
            if replacement is None:
                continue
            phrase, other, inside = replacement
            quoted = any(_contains(q, phrase) for q in quoted_here)
            # At the edge of what is drawn, the spoken neighbour can belong to the line before or after it.
            if not inside and (not quoted or other[0] in context):
                continue
            aligned = _contains(sure, phrase)
            if not aligned and (raw or not quoted):
                continue
            right = other[0]
            as_drawn = [wrong if w == right else w for w in phrase]
            if (wrong in corrections or not _ordinary(token, other) or wrong in raw
                    or any(_contains(q, as_drawn) for q in quotes)
                    or brief_check.find_split_name(wrong, near)
                    or brief_check.find_split_name(right, [(start, end, ' '.join(context))])):
                continue
            checked += 1
            at = c.word_times[i] if i < len(c.word_times) else c.start
            # Two transcripts of one sound can share a mishearing, so without a quoted line the video isn't held.
            f = _finding('project', 'major' if quoted else 'minor',
                         f'Caption reads “{wrong}”; the spoken word is “{right}”.', at,
                         f'{c.item} draws “{c.text}”. The review heard “{" ".join(phrase)}” '
                         + ('in the quoted line.' if quoted else 'in the editing transcript too.'),
                         f'Change “{wrong}” to “{right}” in {c.item}'
                         + (f', or correct the line the plan quotes where “{wrong}” is what is said.' if quoted else
                            f', unless “{wrong}” is what is said.'))
            findings.append(dict(f, check='caption_words'))
    detail = (f'{checked}/{total} drawn words checked against timed speech and a second wording source'
              if checked else 'no timed speech corroborated by an editing transcript or quoted line')
    return findings, _coverage('done' if checked else 'not done', detail)
