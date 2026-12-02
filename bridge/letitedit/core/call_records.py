"""Session-owned MCP completion records, independent of the provider's reply connection (T412)."""
from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from pathlib import Path

ENV = 'LETITEDIT_CALL_RECORDS'
DIRECTORY = 'server-calls'
STARTS = 'call-starts.jsonl'


def identity(tool, arguments):
    # JSON identity preserves omitted defaults and distinguishes true, 1 and 1.0.
    return tool.split('__')[-1], json.dumps(arguments, sort_keys=True, ensure_ascii=False)


def start_exchange(folder, tool, arguments):
    """Count every provider exchange, including answered ones, so a record cannot answer a later duplicate."""
    path = Path(folder) / STARTS
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8-sig').splitlines()] if path.exists() else []
    started = time.time()
    exchange = {'id': uuid.uuid4().hex, 'started_at': started}
    with path.open('a', encoding='utf-8') as stream:
        stream.write(json.dumps({**exchange, 'tool': tool, 'arguments': arguments}) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    return exchange


def update_exchange(folder, exchange, tool, arguments, *, seen=False):
    """Revise ACP's provisional identity in place; answered exchanges keep their reserved position."""
    path = Path(folder) / STARTS
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8-sig').splitlines()]
    row, = [row for row in rows if row['id'] == exchange['id']]
    row.update(tool=tool, arguments=arguments)
    if seen:
        row['seen_by_ai'] = True
    temp = path.with_suffix('.tmp')
    with temp.open('w', encoding='utf-8') as stream:
        for row in rows:
            stream.write(json.dumps(row) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def _reserve_start(folder, record):
    # Immutable server-owned slots survive process restarts and missing result records.
    # Exclusive creation serializes concurrent servers without relying on the OS clock.
    starts = folder / 'starts'
    starts.mkdir(parents=True, exist_ok=True)
    sequence = max((int(p.stem) for p in starts.glob('*.json')), default=-1) + 1
    while True:
        try:
            stream = (starts / f'{sequence:012d}.json').open('x', encoding='utf-8')
            break
        except FileExistsError:
            sequence += 1
    record['sequence'] = sequence
    with stream:
        json.dump(record, stream, ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())


def _write(path, value):
    temp = path.with_suffix('.tmp')
    with temp.open('w', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


class Recording:
    """A started record reserves its place even if cancelled; only a complete result can be reconciled."""

    def __init__(self, tool, arguments, folder=None):
        self.folder = Path(folder or os.environ[ENV]) if folder or os.environ.get(ENV) else None
        self.finished = False
        self.record = {'id': uuid.uuid4().hex, 'tool': tool, 'arguments': json.loads(json.dumps(arguments)),
                       'started_at': time.time(), 'state': 'running'}
        if self.folder:
            self.folder.mkdir(parents=True, exist_ok=True)
            _reserve_start(self.folder, self.record)
            _write(self.folder / (self.record['id'] + '.json'), self.record)

    def finish(self, result):
        if not self.folder or self.finished:
            return
        value = result.model_dump(mode='json', by_alias=True)
        text = '\n'.join(p.get('text', '') for p in value.get('content', []) if p.get('type') == 'text')
        pending = text.startswith('Still working')
        record = {**self.record, 'finished_at': time.time(), 'state': 'pending' if pending else 'finished',
                  'is_error': bool(result.is_error), 'cut_off': False, 'project_changed': None}
        values = [value.get('structuredContent')]
        for part in value.get('content', []):
            if part.get('type') == 'text':
                try:
                    data = json.loads(part['text'])
                    values.extend(data if isinstance(data, list) else [data])
                except (ValueError, TypeError):
                    pass
        for data in values:
            if isinstance(data, dict):
                if data.get('mode') == 'proposal':
                    record['project_changed'] = False
                elif isinstance(data.get('applied'), bool):
                    record['project_changed'] = data['applied']
                elif self.record['tool'] == 'letitedit_timeline_apply' and isinstance(data.get('changes'), list):
                    record['project_changed'] = bool(data['changes'])
        encoded = json.dumps(value, ensure_ascii=False).encode('utf-8')
        if len(encoded) > 65536:
            name = self.record['id'] + '.result.json'
            _write(self.folder / name, value)
            record.update(result_file=name, result_sha256=hashlib.sha256(
                (self.folder / name).read_bytes()).hexdigest())
        else:
            record['result'] = value
        _write(self.folder / (self.record['id'] + '.json'), record)
        # A pending outer response can be replaced by the actual background completion.
        self.finished = not pending


def finished_result(folder, call):
    """Recover only a unique exact tool/JSON exchange, server start and successful finished record."""
    exchange = call.get('server_call')
    if not isinstance(exchange, dict) or not exchange.get('id'):
        return None  # old ledgers have no trustworthy exchange reservation
    key = identity(call['tool'], call.get('arguments') or {})
    server_starts = []
    for path in (Path(folder) / DIRECTORY / 'starts').glob('*.json'):
        row = json.loads(path.read_text(encoding='utf-8-sig'))
        if identity(row['tool'], row['arguments']) == key:
            server_starts.append(row)
    starts = [json.loads(line) for line in (Path(folder) / STARTS).read_text(encoding='utf-8-sig').splitlines()]
    starts = [row for row in starts if identity(row['tool'], row['arguments']) == key]
    # Provider event order cannot correlate identical requests with server dispatches.
    # Even an answered exchange or a start whose result is missing makes the group ambiguous.
    if len(starts) != 1 or len(server_starts) != 1:
        return None
    if starts[0]['id'] != exchange['id'] or starts[0].get('seen_by_ai') or \
            starts[0]['started_at'] != exchange['started_at']:
        return None
    records = []
    for path in (Path(folder) / DIRECTORY).glob('*.json'):
        if path.name.endswith('.result.json'):
            continue
        row = json.loads(path.read_text(encoding='utf-8-sig'))
        if identity(row['tool'], row['arguments']) == key:
            records.append(row)
    if len(records) != 1:
        return None
    original, record = server_starts[0], records[0]
    if any(record.get(k) != value for k, value in original.items() if k != 'state'):
        return None
    if record.get('state') != 'finished' or record.get('is_error') is not False or \
            record.get('cut_off') is not False or record.get('finished_at', 0) < exchange['started_at'] or \
            record['finished_at'] < record['started_at']:
        return None
    if 'result_file' in record:
        name = record['result_file']
        if name != record['id'] + '.result.json':
            return None
        path = Path(folder) / DIRECTORY / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != record.get('result_sha256'):
            return None
        result = json.loads(path.read_text(encoding='utf-8-sig'))
    else:
        result = record.get('result')
    if not isinstance(result, dict) or result.get('isError') is not False or \
            not isinstance(result.get('content'), list):
        return None
    recovered = {'state': 'done', 'server_call_id': record['id'], 'project_changed': record.get('project_changed')}
    if 'result_file' in record:
        recovered.update(tool_result_file=str(path), result_sha256=record['result_sha256'])
    else:
        recovered['tool_result'] = result
    return recovered
