"""The Studio contract's version and its JSON Schemas (contract/schemas), loaded once.

Uses the jsonschema package (in letitedit's own Python). No letitedit imports: the reference fake uses it too.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

CONTRACT_VERSION = '1.8'
MAJOR = 1
CONTRACT_DIR = Path(__file__).resolve().parent / 'contract'
SCHEMAS = CONTRACT_DIR / 'schemas'
EXAMPLES = CONTRACT_DIR / 'examples'
BASE = 'https://letitedit.app/studio/1/'


def version(text):
    """Numeric (major, minor), defaulting to the oldest reader when no version was given."""
    m = re.fullmatch(r'\s*(\d+)\.(\d+)\s*', str(text or ''))
    return (int(m.group(1)), int(m.group(2))) if m else (1, 0)


def sketch_reader(reader_version):
    major, minor = version(reader_version)
    return major == MAJOR and minor >= 8


def writer_version(job):
    # Channel compares the full capabilities reply, including the version on the envelope.
    if job.get('kind') == 'capabilities' and not sketch_reader(job.get('contract_version')):
        return '1.7'
    return CONTRACT_VERSION


def capabilities_version(args):
    """Parse the optional version for the real and reference command lines."""
    if not args:
        return None
    if len(args) != 2 or args[0] != '--contract-version' or not re.fullmatch(r'1\.\d+', args[1]):
        raise ValueError('Use capabilities [--contract-version 1.MINOR].')
    return args[1]


SKETCH_SIZES = {'picture': {'story_9x16': (720, 1280), 'feed_4x5': (720, 900)},
                'clip': {'story_9x16': (540, 960), 'feed_4x5': (544, 680)}}


def sketch_options():
    return {'entry_types': list(SKETCH_SIZES), 'sizes': list(SKETCH_SIZES['picture']),
            'limits': {'max_entries': 200, 'max_sources': 30, 'min_target_s': 1, 'max_target_s': 90,
                       'max_bytes': 8_000_000, 'picture_timeout_s': 60, 'clip_timeout_s': 120}}


def ai_engines(reader_version):
    major, minor = version(reader_version)
    if major == MAJOR and minor >= 7:
        return ('claude', 'codex', 'antigravity')
    return ('claude', 'codex')


@lru_cache(maxsize=1)
def _loaded():
    from referencing import Registry, Resource
    reg = Registry()
    docs = {}
    for f in sorted(SCHEMAS.rglob('*.schema.json')):
        doc = json.loads(f.read_text(encoding='utf-8-sig'))
        reg = reg.with_resource(doc['$id'], Resource.from_contents(doc))
        docs[f.relative_to(SCHEMAS).as_posix()] = doc
    return reg, docs


def schema(name):
    """'job', 'status', 'event', 'result', 'common' or 'kinds/<kind>'."""
    return _loaded()[1][f'{name}.schema.json']


@lru_cache(maxsize=64)
def _validator(ref):
    from jsonschema import Draft202012Validator
    reg, _ = _loaded()
    return Draft202012Validator({'$ref': ref}, registry=reg)


def problems(doc, name):
    """[{'field', 'message'}] where doc doesn't match the schema `name` (empty: it matches)."""
    v = _validator(BASE + f'{name}.schema.json')
    out = []
    for e in sorted(v.iter_errors(doc), key=lambda e: [str(p) for p in e.absolute_path]):
        field = '.'.join(str(p) for p in e.absolute_path) or '(top)'
        out.append({'field': field, 'message': e.message[:300]})
    return out


def kinds():
    return list(schema('common')['$defs']['kind']['enum'])


def inputs_properties(kind):
    """The inputs fields a kind's schema names (for 'field_ignored' warnings)."""
    try:
        return set(schema(f'kinds/{kind}')['$defs']['inputs'].get('properties', {}))
    except KeyError:
        return set()


def job_properties():
    return set(schema('job')['properties'])
