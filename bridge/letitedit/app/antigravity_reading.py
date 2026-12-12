"""The manuals (skills, their references, guide sections) as Antigravity can take them: in parts that arrive whole, with
a check on agy's own record that they did. Antigravity only.

agy 1.5.20 keeps 10,240 bytes of a tool's reply and replaces the middle of a longer one with a marker, so a manual read
in one call loses most of its text. Here a manual is cut at line ends into parts of at most PART bytes, each reply under
a line with its part's checksum.

    part_text(ref)         a reply: '<ref>@<n>' is that part; '<ref>' the whole when it fits, else its first part
    page(ref, text, n)     the same for a text the caller has
    bounded(refs)          letitedit_skill(sections=refs) for this client
    shown(text, again)     any other manual reply, or what to ask for instead when it wouldn't arrive whole
    reading(ref)           the rows ({ref, part, of, call, bytes, sha256}) whose replies are the whole manual
    unread(rows, log)      the calls whose parts agy's record of the session doesn't show arriving whole

A ref is '<skill>', '<skill>#<section>', '<skill>/references/<file>' or 'guide:<topic>'.
"""
import hashlib
import json
import re

from letitedit.core import paths

PART = 9_000            # bytes of manual in one reply; agy keeps 10,240 of a reply, its own two header lines included


def reply_bytes(text):
    """Text as JSON, counting escaped controls, quotes and Unicode conservatively too."""
    return len(json.dumps(text, ensure_ascii=True).encode('utf-8'))


def file_page(path, text, offset, limit):
    """A stage file read, with the exact next character offset before agy can cut its reply.

    `text` starts at `offset` and contains up to `limit + 1` characters (the extra one detects more to read).
    Short complete reads keep their original text. Images bypass this function.
    """
    if len(text) <= limit and reply_bytes(text) <= PART:
        return text

    def page(end):
        body = text[:end]
        more = (f'The next part: letitedit_stage_read(path={json.dumps(str(path))}, '
                f'offset={offset + end}, limit={limit})' if end < len(text) else 'End of file.')
        return f'--- characters {offset} to {offset + end} ---\n{body}\n--- END ---\n{more}'

    low, high = 0, min(len(text), limit)
    while low < high:
        middle = (low + high + 1) // 2
        if reply_bytes(page(middle)) <= PART:
            low = middle
        else:
            high = middle - 1
    if low == 0:
        raise ValueError('Use a shorter relative path to read this file in parts.')
    return page(low)


GUIDES = ('edits', 'items', 'effects', 'code', 'ops')       # the sections a stage's start attaches


def _manual(ref):
    if not ref.startswith('guide:'):
        from letitedit.app import skill_sections
        return skill_sections.read([ref]).replace('\r\n', '\n')
    topic = ref[len('guide:'):]
    if topic == 'ops':
        from letitedit.timeline import op_specs
        return op_specs.text().replace('\r\n', '\n')
    guide = (paths.CODE_ROOT / 'GUIDE_V2.md').read_text(encoding='utf-8-sig').replace('\r\n', '\n')
    for part in re.split(r'(?m)(?=^## [a-z]+:)', guide)[1:]:
        if part.startswith(f'## {topic}:'):
            return part
    raise ValueError(f'The guide has no section {topic!r}.')


def opening():
    """The guide's opening and closing lines without its tool list (each tool's own description is in the session's
    tool list already) or its Python route (a session has no shell)."""
    guide = (paths.CODE_ROOT / 'GUIDE_V2.md').read_text(encoding='utf-8-sig').replace('\r\n', '\n')
    text = re.split(r'(?m)(?=^## [a-z]+:)', guide)[0]
    text = re.sub(r'(?m)^- `letitedit_[a-z0-9_]+`:.*\n|^## Tools\n', '', text)
    return re.sub(r'Every tool is also a function of the\s+Python module `[^`]+`\s+\(`letitedit_ai\.tool\(name, '
                  r'\*\*params\)` reaches any of them\), and\s+every picture', 'Every picture', text).strip() + '\n'


def _cut(line, limit):
    """A line as pieces of at most `limit` bytes (characters kept whole)."""
    out, size = [''], 0
    for char in line:
        wide = len(char.encode('utf-8'))
        if size + wide > limit:
            out.append('')
            size = 0
        out[-1] += char
        size += wide
    return out


def parts(text, limit=PART):
    """The text cut at line ends into pieces of at most `limit` UTF-8 bytes; joined they are the text exactly."""
    out, size = [''], 0
    for line in text.splitlines(keepends=True):
        for piece in _cut(line, limit) if len(line.encode('utf-8')) > limit else [line]:
            wide = len(piece.encode('utf-8'))
            if out[-1] and size + wide > limit:
                out.append('')
                size = 0
            out[-1] += piece
            size += wide
    return out


def call(ref, number=None):
    """The tool call that reads `ref` (its part `number`)."""
    ref += f'@{number}' if number else ''
    if ref.startswith('guide:'):
        return f'letitedit_guide("{ref[len("guide:"):]}")'
    return f'letitedit_skill(sections=["{ref}"])'


def _row(ref, number, total, body):
    data = body.encode('utf-8')
    return {'ref': ref, 'part': number, 'of': total, 'call': call(ref, number if total > 1 else None),
            'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}


def page(ref, text, number=None):
    """Part `number` of a manual's text as a reply (its first part without one)."""
    pieces = parts(text)
    number = str(number or 1)
    if not number.isdigit() or not 1 <= int(number) <= len(pieces):
        raise ValueError(f'{ref} has parts 1 to {len(pieces)}.')
    number = int(number)
    row = _row(ref, number, len(pieces), pieces[number - 1])
    more = '' if number == len(pieces) else f'The next part: {call(ref, number + 1)}\n'
    return (f'--- {ref} | part {number} of {len(pieces)} | sha256:{row["sha256"]} ---\n{pieces[number - 1]}\n'
            f'--- END {ref} | part {number} of {len(pieces)} ---\n{more}')


def part_text(ref):
    ref, _, number = str(ref).strip().partition('@')
    return page(ref, _manual(ref), number)


def reading(ref):
    pieces = parts(_manual(ref))
    return [_row(ref, number, len(pieces), piece) for number, piece in enumerate(pieces, 1)]


def bounded(refs):
    """One ref: its part. Several: together while they fit one reply, else the calls that read them one at a time."""
    refs = [str(ref).strip() for ref in refs]
    if len(refs) == 1:
        return part_text(refs[0])
    replies = [part_text(ref) for ref in refs]
    if sum(len(text.encode('utf-8')) for text in replies) <= PART:
        return '\n'.join(replies)
    return ('These are too long for one reply in this app (it keeps about 10,000 bytes of a reply and cuts the rest). '
            'Nothing was read yet. Read them one call at a time:\n' + '\n'.join('- ' + call(ref) for ref in refs))


def shown(text, again):
    size = len(text.encode('utf-8'))
    return text if size <= PART else (f'That reply is {size:,} bytes and this app keeps about 10,000 bytes of one. '
                                      + again)


PART_REPLY = re.compile(r'--- (\S+) \| part (\d+) of (\d+) \| sha256:([0-9a-f]{64}) ---\n(.*?)\n'
                        r'--- END \1 \| part \2 of \3 ---', re.S)


def _strings(value):
    if isinstance(value, str):
        yield value
        if value.lstrip()[:1] in ('{', '[', '"'):       # agy gives some results as JSON text
            try:
                inner = json.loads(value)
            except ValueError:
                return
            if not isinstance(inner, str) or inner != value:
                yield from _strings(inner)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def arrived(log):
    """The checksums of the manual parts a session's native record shows whole in a completed call of letitedit's own
    reading tools (the body of a reply agy cut no longer matches the checksum above it)."""
    found, calls = set(), {}
    try:
        lines = open(log, encoding='utf-8-sig')
    except (OSError, TypeError):
        return found
    with lines:
        for line in lines:
            try:
                update = json.loads(line).get('update') or {}
            except (ValueError, AttributeError):
                continue
            if update.get('sessionUpdate') not in ('tool_call', 'tool_call_update'):
                continue
            ident = update.get('toolCallId')
            calls[ident] = {**calls.get(ident, {}), **{k: v for k, v in update.items() if v}}
            if update.get('status') != 'completed' or not _reading_tool(calls[ident]):
                continue
            for text in _strings([update.get('rawOutput'), update.get('content')]):
                for match in PART_REPLY.finditer(text.replace('\r\n', '\n')):
                    if hashlib.sha256(match.group(5).encode('utf-8')).hexdigest() == match.group(4):
                        found.add(match.group(4))
    return found


def _reading_tool(update):
    meta = (update.get('_meta') or {}).get('mcp') or {}
    named = f"{meta.get('tool') or ''} {update.get('name') or ''} {update.get('title') or ''}"
    return 'letitedit_skill' in named or 'letitedit_guide' in named


def unread(required, log):
    if not required:
        return []
    seen = arrived(log)
    return [row['call'] for row in required if row['sha256'] not in seen]
