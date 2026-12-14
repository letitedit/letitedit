"""The person's concrete requests in brief.json. A decision records what the editor did, never proof of the edit."""
from __future__ import annotations

from collections import Counter
import json
import os
from pathlib import Path
import re


WHOLE = 'whole video'     # a request about the whole file (format, length, style, delivery) has no one time
TIME = r'(?:(?:\d+:[0-5]\d|\d+):[0-5]\d(?:\.\d+)?|\d+(?:\.\d+)?s)'
CLIP = r'(?:clip )?[\w.-]+'
# What only the closing message or the final look can meet, in the app's own words (new_video_request) and the ways
# a run splits them. Such a request is not overdue at a review; delivery still waits for its decision.
HANDOVER = re.compile(r'\bdone, open it for me\b|\bstate the review verdict\b|\btell me the story in two lines\b'
                      r'|\b(?:new hook|hook candidates)\b', re.I)


def at_handover(text):
    return bool(HANDOVER.search(text))


def check_where(key, where):
    """Refused as it is written: a note in the time field would only be found by the review."""
    if (where.lower() == WHOLE or re.fullmatch(TIME, where)
            or re.fullmatch(CLIP, where) and not re.fullmatch(r'[\d.]+', where)):
        return
    raise ValueError(f'Ask {key}: "{where}" is not a place. Give one time such as "0:04" or "4.5s" (where it starts, '
                     'not a range), a clip id, or "whole video", with no note after it.')


def check_places(previous, replacement):
    """check_where on every placement a rewritten brief changes. What was saved before is left to the review."""
    def placed(brief):
        rows = brief.get('asks') if isinstance(brief, dict) else None
        return {_text(row.get('id')): _text(row.get('where')) for row in rows if isinstance(row, dict)
                and row.get('status') == 'placed'} if isinstance(rows, list) else {}

    before = placed(previous)
    for key, where in placed(replacement).items():
        if where and where != before.get(key):
            check_where(key, where)


def studio(work=None):
    """Both Studio launchers supply a job instance. Its saved markers also work outside that process."""
    return (os.environ.get('LETITEDIT_INSTANCE', '').startswith('studio-')
            or bool(os.environ.get('LETITEDIT_NEW_VIDEO_PREPARED_PROJECT'))
            or 'LETITEDIT_STUDIO_LEGACY_CRITIC' in os.environ
            or bool(work and any((work / name).is_file() for name in ('studio-request.txt', 'studio-sources.json'))))


def read(path):
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
    except (FileNotFoundError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def saved(work, *, parent=True):
    """One ledger per .mlt. A parent brief can seed sibling cuts but never receives a decision."""
    local = read(work / 'brief.json')
    if not parent or 'asks' in local:
        return local
    shared = read(work.parent / 'brief.json')
    if 'asks' not in shared:
        return local or shared
    rows = shared['asks']
    if isinstance(rows, list):
        rows = [{k: v for k, v in row.items() if k not in ('status', 'reason', 'where')}
                if isinstance(row, dict) else row for row in rows]
    return {**(local or shared), 'asks': rows}


def for_review(brief, project):
    """Overrides can set the review's other fields, never replace a saved list of requests."""
    work = Path(project).with_suffix('.letitedit') if project else None
    if studio(work) or str((brief or {}).get('turbo', '')).lower() in ('true', '1', 'yes', 'on'):
        return {k: v for k, v in brief.items() if k != 'asks'} if brief else brief
    if work:
        current = saved(work)
        if 'asks' in current:
            return {**(brief or {}), 'asks': current['asks']}
    return brief


def current(project, report, duration=None):
    """A stale or unresolved list cannot authorize delivery, even after the last critic round."""
    if not project:
        return not (report.get('brief') or {}).get('asks')
    work = Path(project).with_suffix('.letitedit')
    if studio(work):
        return True
    brief = for_review(saved(work), None)
    rows = parse(brief) if duration is None else placements(brief, duration, project)
    checked = (report.get('brief') or {}).get('asks', [])
    owner = (report.get('brief') or {}).get('ask_project')
    if owner and owner != Path(project).name:
        return False
    if any(row.get('problem') or row.get('later') for row in rows) or len(rows) != len(checked):
        return False
    # One left for the hand-over is decided after its review: that alone makes the review no older.
    return all((row['id'], row['text']) == (seen.get('id'), seen.get('text')) if seen.get('later') else row == seen
               for row, seen in zip(rows, checked))


def _text(value):
    return value.strip() if isinstance(value, str) else ''


def _problem(row):
    status = row.get('status', 'open')
    if status == 'open':
        return 'No decision recorded yet.'
    if status == 'placed':
        return '' if _text(row.get('where')) else 'The time or clip is missing.'
    if status in ('declined', 'not_possible'):
        return '' if _text(row.get('reason')) else 'The reason is missing.'
    return 'The decision was unclear.'


def parse(brief):
    """Read every ask, including malformed and unfinished ones, so review can flag them individually."""
    rows = brief.get('asks', [])
    if not isinstance(rows, list):
        return [{'id': '', 'text': 'Your requests', 'problem': 'The list of requests could not be read.'}]
    rows = [row if isinstance(row, dict) else {} for row in rows]
    ids = Counter(_text(row.get('id')) for row in rows)
    result = []
    for index, row in enumerate(rows, 1):
        key, text = _text(row.get('id')), _text(row.get('text'))
        problem = ('Each request needs a unique id.' if not key or ids[key] > 1 else
                   'The request text is missing.' if not text else _problem(row))
        item = {'id': key, 'text': text or f'Request {index}', 'status': row.get('status', 'open')}
        if problem:
            item['problem'] = problem
        elif item['status'] == 'placed':
            item['where'] = _text(row['where'])
        else:
            item['reason'] = _text(row['reason'])
        result.append(item)
    return result


def check_rewrite(previous, replacement):
    """A later stage can revise the brief, but a dropped request would disappear from review."""
    original = {item['id']: item['text'] for item in parse(previous) if item['id']}
    seen = set()
    for item in parse(replacement if isinstance(replacement, dict) else {}):
        key = item['id']
        if key in seen or (key in original and original[key] != item['text']):
            raise ValueError(f'Keep the original text of {key}. Give a different request a new id.')
        seen.add(key)
    missing = original.keys() - seen
    if missing:
        raise ValueError('Keep these requests in brief.json and record their decisions: ' + ', '.join(sorted(missing)))
    check_places(previous, replacement)


def mark(brief, change):
    """Replace one decision by id, keeping the request and clearing any superseded evidence."""
    key = _text(change.get('id')) if isinstance(change, dict) else ''
    text = _text(change.get('text')) if key else ''
    if text and isinstance(brief, dict) and 'asks' not in brief:
        brief['asks'] = []
    rows = brief.get('asks') if isinstance(brief, dict) else None
    if not key or not isinstance(rows, list):
        raise ValueError('An ask note needs an id from the asks list in brief.json.')
    matches = [row for row in rows if isinstance(row, dict) and _text(row.get('id')) == key]
    if text and not matches and change.get('status', 'open') == 'open':
        rows.append({'id': key, 'text': text})
        return
    if text and matches and text != _text(matches[0].get('text')):
        raise ValueError(f'Give a different request a new id. Keep the original text of {key}.')
    if len(matches) != 1:
        raise ValueError(f'Expected one request with id {key} in brief.json, found {len(matches)}.')
    status = change.get('status')
    if status != 'open':
        problem = _problem(change)
        if problem:
            raise ValueError(problem)
        if status == 'placed':
            check_where(key, _text(change['where']))
    row = matches[0]
    row.pop('where', None)
    row.pop('reason', None)
    row['status'] = status
    if status != 'open':
        field = 'where' if status == 'placed' else 'reason'
        row[field] = _text(change[field])


def placements(brief, duration, project):
    """Check where to look, not whether the picture or sound actually delivers the request."""
    items = parse(brief)
    clips = None
    for item in items:
        if item.get('status') == 'open' and item.get('problem') == _problem({}) and at_handover(item['text']):
            del item['problem']
            item['later'] = True
        if 'where' not in item:
            continue
        where = item['where']
        if where.lower() == WHOLE:
            continue
        if re.fullmatch(TIME, where):
            seconds = 0.0
            for part in where.rstrip('s').split(':'):
                seconds = seconds * 60 + float(part)
            if duration is not None and seconds < duration:
                continue
        elif re.fullmatch(CLIP, where):
            if clips is None:
                from letitedit.timeline import edit_script
                try:
                    script = edit_script.read(str(project)) if project else {}
                    clips = {i['id'] for t in script.get('tracks', []) if t.get('hide') != 'both'
                             for i in t.get('items', []) if i.get('id')}
                except Exception:  # A cut the reviewer could not read cannot confirm a clip.
                    clips = set()
            if where.removeprefix('clip ') in clips:
                continue
        item['problem'] = f'The location “{where}” could not be found in this cut.'
    return items
