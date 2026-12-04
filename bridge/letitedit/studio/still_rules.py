"""What a still's inputs may hold, answered before it runs (contract 1.8: `validate`, and so `submit` and the inbox).

still.py refuses the same things again when it runs; its own messages and codes are unchanged. Nothing of letitedit's is
imported but the contract's version: the reference fake answers these rules too.
"""
from __future__ import annotations

import letitedit.studio.contract_schemas as contract

TITLE_CHARS, QUOTE_CHARS, FACT_LINES, FACT_CHARS = 48, 180, 3, 100
SIZES = {'story_9x16': (1080, 1920), 'feed_4x5': (1080, 1350)}      # feed_4x5 for a 1.8 job only; every layout makes both
PICTURES = {'photo': (1, 1), 'photo_dump': (1, 10), 'before_after': (2, 2), 'this_or_that': (2, 2), 'quote': (0, 1),
            'fact_card': (0, 1)}
FIELDS = {'photo': {'title'}, 'photo_dump': {'title'}, 'before_after': {'before', 'after'},
          'this_or_that': {'question', 'left', 'right'}, 'quote': {'quote', 'attribution'},
          'fact_card': {'title', 'lines'}}
REQUIRED = {'this_or_that': ('question', 'left', 'right'), 'fact_card': ('title',)}


def _text(field, message):
    return {'field': f'inputs.text.{field}' if field else 'inputs.text', 'code': 'still_text', 'message': message}


def text_problems(inp):
    """Every problem of inputs.text for its layout (an unknown layout: none, that is layout_unknown's)."""
    kind, text = inp.get('layout'), inp.get('text') or {}
    if kind not in FIELDS:
        return []
    out = [_text(k, f'The layout {kind} has no text field "{k}".') for k in sorted(set(text) - FIELDS[kind])]
    bad = {k for k, v in text.items() if k in FIELDS[kind] and not isinstance(v, (str, list))
           and (v or kind != 'before_after')}              # an empty label is drawn as its default
    out += [_text(k, f'{k} must be text.') for k in sorted(bad)]
    if kind in ('photo', 'photo_dump'):
        title = text.get('title')
        if title and 'title' not in bad and (not isinstance(title, str) or '\n' in title or len(title) > TITLE_CHARS):
            out.append(_text('title', f'A photo takes at most one short line ({TITLE_CHARS} characters).'))
    elif kind == 'quote':
        quote = text.get('quote')
        if 'quote' not in bad and (not isinstance(quote, str) or not 1 <= len(quote) <= QUOTE_CHARS):
            out.append(_text('quote', f'Supply a quote of 1 to {QUOTE_CHARS} characters.'))
    elif kind == 'fact_card':
        lines = text.get('lines')
        if 'lines' not in bad:
            if not isinstance(lines, list) or not 1 <= len(lines) <= FACT_LINES:
                out.append(_text('lines', f'Supply 1 to {FACT_LINES} fact lines.'))
            elif any(not isinstance(s, str) or not s.strip() or len(s) > FACT_CHARS for s in lines):
                out.append(_text('lines', f'Each fact line must contain 1 to {FACT_CHARS} characters.'))
    for k in REQUIRED.get(kind, ()):
        if k not in bad and (not isinstance(text.get(k), str) or not text[k].strip()):
            out.append(_text(k, f'The layout {kind} needs the text field "{k}".'))
    return out


def picture_problems(inp):
    kind = inp.get('layout')
    if kind not in PICTURES:
        return []
    lo, hi = PICTURES[kind]
    if lo <= len(inp.get('pictures') or []) <= hi:
        return []
    return [{'field': 'inputs.pictures', 'code': 'still_pictures',
             'message': f'{kind} takes {lo if lo == hi else f"{lo} to {hi}"} pictures.'}]


def sizes(version):
    """The still sizes a job or reader of this contract version can ask for."""
    return [s for s in SIZES if s == 'story_9x16' or contract.sketch_reader(version)]


def size_problems(inp, version):
    """One problem for each size asked for that the layout isn't made in. Its text and picture limits are the same in
    every size."""
    made, name = sizes(version), inp.get('layout')
    out = []
    for size in dict.fromkeys(inp.get('sizes') or []):
        if size in made:
            continue
        why = (f'{size} needs a job of contract 1.8 or later' if size in SIZES else
               f'The layout {name} is not made as {size}')
        out.append({'field': 'inputs.sizes', 'code': 'still_size',
                    'message': f'{why}; this job can ask for {", ".join(made)}.'})
    return out


def catalogue(layouts):
    """The layouts a 1.8 reader gets: their text limits and sizes stated (older readers get them word for word as
    before)."""
    notes = {'photo_dump': {'title': f'optional single short line on each photo, at most {TITLE_CHARS} characters'},
             'fact_card': {'lines': f'list of 1-{FACT_LINES} supplied facts, each at most {FACT_CHARS} characters'}}
    return [{**one, 'fields': {**one['fields'], **notes.get(one['id'], {})}, 'sizes': list(SIZES)} for one in layouts]
