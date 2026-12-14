"""The Studio contract's test suite: one suite, run against the reference fake or a real letitedit.

    python contract_tests.py --target fake                       the fake (bridge/letitedit/studio/fake.py)
    python contract_tests.py --target real                       letitedit (bridge/letitedit_studio.py), test kinds on
    python contract_tests.py --target fake --cli "<command>"     another implementation's command line

Black box: every check runs the command line and reads the job folders, as a caller does. Each run uses its own
Studio folder and temporary job folders, and leaves nothing behind. On the real letitedit only 'capabilities' runs a
real kind; the mechanics are steered by job.json's x_test (honoured only with LETITEDIT_STUDIO_TEST_KINDS=1).
Needs Python 3.10+ and jsonschema 4.18 or later (and Pillow for any target but the reference fake). In the public
source release, from its top folder:
    python bridge/letitedit/studio/contract/tests/contract_tests.py --target fake
(about three minutes; add `-k capabilities` for a first check of a few seconds). A few checks skip there: those
only for a real letitedit, and one whose fixtures (a caller's own still jobs) are internal.
"""
from __future__ import annotations

import contextlib
import copy
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

CONTRACT = Path(__file__).resolve().parents[1]
STUDIO = CONTRACT.parent
BRIDGE = STUDIO.parents[1]
sys.path.insert(0, str(BRIDGE))

import letitedit.studio.contract_schemas as contract   # noqa: E402

CONFIG = {'target': os.environ.get('STUDIO_CONTRACT_TARGET', 'fake'), 'cli': None, 'env': {}, 'home': None}
NO_WINDOW = 0x08000000
FINAL = ('done', 'failed', 'cancelled')
MEDIA = {'video', 'cover', 'proxy', 'poster', 'image', 'motion_still', 'evidence'}


def configure(target='fake', cli=None, extra_env=None):
    """Point the suite at an implementation. The Studio folder is a new temporary folder."""
    home = Path(tempfile.mkdtemp(prefix='studio-contract-home-'))
    env = {'PYTHONIOENCODING': 'utf-8', 'PYTHONUTF8': '1'}
    CONFIG['reference_fake'] = target == 'fake' and not cli
    if target == 'fake':
        cli = cli or [sys.executable, str(STUDIO / 'fake.py'), '--home', str(home)]
        env['LETITEDIT_STUDIO_FAKE_IDLE'] = '8'
    else:
        cli = cli or [sys.executable, str(BRIDGE / 'letitedit_studio.py')]
        env.update(LETITEDIT_STUDIO_HOME=str(home), LETITEDIT_STUDIO_TEST_KINDS='1', LETITEDIT_STUDIO_PERSON_CHECK='0',
                   LETITEDIT_JOBS_IDLE='8', LETITEDIT_LOCK_PRIORITY='dev')
    env.update(extra_env or {})
    CONFIG.update(target=target, cli=list(cli), env=env, home=home)


def cli(*args, timeout=120):
    t0 = time.monotonic()
    run = subprocess.run(CONFIG['cli'] + [str(a) for a in args], capture_output=True, text=True, encoding='utf-8',
                         errors='replace', timeout=timeout, env={**os.environ, **CONFIG['env']},
                         creationflags=NO_WINDOW if os.name == 'nt' else 0)
    if os.environ.get('STUDIO_CONTRACT_TRACE') and time.monotonic() - t0 > 2:
        name = Path(str(args[1])).name if len(args) > 1 else ''
        sys.stderr.write(f'[slow {time.monotonic() - t0:.1f} s] {args[0]} {name}\n')
    try:
        data = json.loads(run.stdout) if run.stdout.strip() else None
    except ValueError:
        data = {'raw': run.stdout[-2000:]}
    return run.returncode, data, run.stderr


def read(path, default=None):
    for _ in range(10):
        try:
            return json.loads(Path(path).read_text(encoding='utf-8-sig'))
        except FileNotFoundError:
            return default
        except (PermissionError, ValueError):
            time.sleep(0.1)
    return default


def events(folder):
    out = []
    try:
        lines = Path(folder, 'events.jsonl').read_text(encoding='utf-8').splitlines()
    except FileNotFoundError:
        return out
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def wait_until(ready, timeout=60):
    """Wait for a published file/state, including when another entry point is finishing its claim."""
    deadline = time.monotonic() + timeout
    while not ready() and time.monotonic() < deadline:
        time.sleep(0.1)


def plain_picture(path, size):
    """A plain picture for a job's input. Drawn with Pillow when it is there (letitedit's own Python has it); the
    reference fake opens no picture, so for it a placeholder file does on a Python with only jsonschema. Another
    implementation (--cli) may open it, so it needs Pillow."""
    try:
        from PIL import Image
    except ImportError:
        if not CONFIG.get('reference_fake'):
            raise
        Path(path).write_bytes(b'a placeholder picture: the reference fake never opens it\n')
        return
    Image.new('RGB', size, 'teal').save(path)


def sha256(path):
    import hashlib
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Base(unittest.TestCase):
    """Job folders under a temporary folder whose name has spaces and non-ASCII letters."""

    @classmethod
    def setUpClass(cls):
        if not CONFIG['cli']:
            configure(CONFIG['target'])
        cls.tmp = Path(tempfile.mkdtemp(prefix='studio contract Café ü '))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def folder(self, name):
        d = self.tmp / name
        d.mkdir(parents=True, exist_ok=True)
        return d

    def job(self, job_id, kind='capabilities', inputs=None, folder=None, **top):
        folder = folder or self.folder(job_id)
        data = {'contract_version': '1.0', 'job_id': job_id, 'kind': kind, 'priority': 'normal', 'inputs': inputs or {}}
        data.update(top)
        (folder / 'job.json').write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        return folder

    def wait_final(self, folder, timeout=120):
        t0 = time.monotonic()
        seen = []
        while time.monotonic() - t0 < timeout:
            code, st, err = cli('status', folder)
            self.assertEqual(code, 0, err or st)
            seen.append(st['state'])
            if st['state'] in FINAL:
                return st, seen
            time.sleep(0.3)
        self.fail(f'{folder} did not finish in {timeout} s; states {seen[-5:]}')

    def check_result(self, folder, state=None):
        r = read(folder / 'result.json')
        self.assertIsNotNone(r, 'result.json missing at a final state')
        self.assertEqual(contract.problems(r, 'result'), [])
        if state:
            self.assertEqual(r['state'], state, r.get('error'))
        self.assertEqual(contract.problems(read(folder / 'status.json'), 'status'), [])
        for e in events(folder):
            self.assertEqual(contract.problems(e, 'event'), [], e)
        listed = {}
        for o in r['outputs']:
            p = folder / o['path']
            self.assertTrue(p.is_file(), o['path'])
            self.assertEqual(p.stat().st_size, o['bytes'], o['path'])
            self.assertEqual(sha256(p), o['sha256'], o['path'])
            if o['role'] in MEDIA:
                self.assertEqual(o.get('location_metadata'), 'none', o['path'])
            listed[o['path']] = o
        refs = [(r.get('proxy') or {}).get('video'), (r.get('proxy') or {}).get('poster'),
                (r.get('review') or {}).get('path')]
        refs += [f['path'] for rule in r.get('rules') or [] for f in rule.get('frames') or []]
        for ref in filter(None, refs):
            self.assertIn(ref, listed)
        job = read(folder / 'job.json') or {}
        rules = (job.get('inputs') or {}).get('rules')
        if rules is not None and r['state'] == 'done' and r['kind'] != 'batch_shorts':
            self.assertEqual([x['id'] for x in r.get('rules') or []], [x['id'] for x in rules])
        seqs = [e['seq'] for e in events(folder)]
        self.assertEqual(seqs, list(range(1, len(seqs) + 1)), 'events seq must run 1, 2, 3 ...')
        self.assertEqual(events(folder)[-1]['type'], r['state'])
        return r

    def _from_example(self, name, job_id, **changes):
        data = copy.deepcopy(read(contract.EXAMPLES / name))
        data['job_id'] = job_id
        data.pop('output_dir', None)
        data.update(changes)
        folder = self.folder(job_id)
        sources = self.folder('sources')
        sys.path.insert(0, str(BRIDGE))
        import letitedit.studio.validate as validate
        for field, path, kind in validate.source_paths(data):
            name_ = Path(path).name or 'folder'
            target = sources / name_
            if kind == 'folder':
                target.mkdir(exist_ok=True)
            else:
                target.write_bytes(b'placeholder')
            node, keys = data, field.split('.')
            for k in keys[:-1]:
                node = node[int(k)] if k.isdigit() else node[k]
            node[int(keys[-1]) if keys[-1].isdigit() else keys[-1]] = str(target)
        for k in ('end_card', 'logo'):
            (data.get('inputs') or {}).get('brand_kit', {}).pop(k, None)
        (folder / 'job.json').write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        return folder


class Schemas(Base):
    def test_schemas_valid_and_refs_resolve(self):
        from jsonschema import Draft202012Validator
        reg, docs = contract._loaded()
        for name, doc in docs.items():
            Draft202012Validator.check_schema(doc)
            stack = [doc]
            while stack:
                node = stack.pop()
                if isinstance(node, dict):
                    if '$ref' in node:
                        reg.resolver(base_uri=doc['$id']).lookup(node['$ref'])
                    stack.extend(node.values())
                elif isinstance(node, list):
                    stack.extend(node)

    def test_every_example_matches(self):
        kinds = set(contract.kinds())
        self.assertEqual(kinds - {d.name for d in contract.EXAMPLES.iterdir() if d.is_dir()}, set())
        records = {'files.jsonl': 'file_record', 'moments.jsonl': 'moment_record', 'photos.jsonl': 'photo_record',
                   'changes.jsonl': 'change_record'}
        from jsonschema import Draft202012Validator
        reg, _ = contract._loaded()
        for f in sorted(contract.EXAMPLES.rglob('*.json*')):
            if f.suffix == '.jsonl':
                which = 'event' if f.name == 'events.jsonl' else None
                for line in f.read_text(encoding='utf-8').splitlines():
                    doc = json.loads(line)
                    if which:
                        self.assertEqual(contract.problems(doc, 'event'), [], f)
                    else:
                        v = Draft202012Validator({'$ref': contract.BASE + 'kinds/index.schema.json#/$defs/'
                                                  + records[f.name]}, registry=reg)
                        self.assertEqual(list(v.iter_errors(doc)), [], f)
                continue
            name = f.name.split('-')[0].split('.')[0]
            with self.subTest(example=str(f.relative_to(contract.EXAMPLES))):
                self.assertEqual(contract.problems(json.loads(f.read_text(encoding='utf-8')), name), [])


class Validate(Base):
    def codes(self, folder):
        code, report, _ = cli('validate', folder)
        return code, {p['code'] for p in report['problems']}, report

    def test_a_good_job_is_valid(self):
        code, codes, report = self.codes(self.job('v-good'))
        self.assertEqual((code, codes), (0, set()), report)

    def test_broken_jobs(self):
        footage = self.folder('v-footage')
        clip = footage / 'clip.mov'
        clip.write_bytes(b'not really a video')
        inside = footage / 'job inside'
        inside.mkdir(exist_ok=True)
        cases = {
            'no kind': (self.job('v-nokind'), {'invalid_job'}, lambda d: d.pop('kind')),
            'major 2': (self.job('v-major'), {'unsupported_version'}, lambda d: d.update(contract_version='2.0')),
            'preview without a look': (self.job('v-nolook'), {'invalid_job'},
                                       lambda d: d.update(kind='short', inputs={'tier': 'preview', 'idea': {},
                                                                                'sources': {'none': True},
                                                                                'platforms': ['tiktok']})),
            'path and moment': (self.job('v-both'), {'invalid_job'},
                                lambda d: d.update(kind='short', inputs={'tier': 'preview', 'look_id': 'auto', 'idea': {},
                                                                         'platforms': ['tiktok'], 'sources': {'pieces': [
                                                                             {'path': str(clip),
                                                                              'moment_id': 'm_0123456789abcdef0123'}]}})),
            'revise without from_job': (self.job('v-revise'), {'invalid_job'},
                                        lambda d: d.update(kind='revise', inputs={'notes': [{'text': 'x'}]})),
            'inside a source folder': (self.job('v-inside', folder=inside), {'output_dir_refused'},
                                       lambda d: d.update(kind='index', inputs={'folders': [str(footage)]})),
            'missing footage': (self.job('v-missing'), {'source_missing'},
                                lambda d: d.update(kind='index', inputs={'folders': [str(footage / 'gone')]})),
        }
        for name, (folder, want, change) in cases.items():
            with self.subTest(case=name):
                data = read(folder / 'job.json')
                change(data)
                (folder / 'job.json').write_text(json.dumps(data), encoding='utf-8')
                code, codes, report = self.codes(folder)
                self.assertEqual(code, 2, report)
                self.assertTrue(want <= codes, (want, codes))

    def test_a_bad_job_id_is_refused(self):
        folder = self.job('v-badid')
        data = read(folder / 'job.json')
        data['job_id'] = 'has space'
        (folder / 'job.json').write_text(json.dumps(data), encoding='utf-8')
        code, codes, _ = self.codes(folder)
        self.assertEqual(code, 2)
        self.assertIn('invalid_job', codes)


class Mechanics(Base):
    def test_submit_follow_finish(self):
        folder = self.job('m-run', x_test={'stages': 3, 'stage_s': 0.4})
        code, st, err = cli('submit', folder)
        self.assertEqual(code, 0, err or st)
        self.assertIn(st['state'], ('queued', 'running'))     # a free worker may have started it already
        self.assertEqual(contract.problems(st, 'status'), [])
        final, seen = self.wait_final(folder)
        order = {'queued': 0, 'running': 1, 'done': 2, 'failed': 2, 'cancelled': 2}
        self.assertEqual(seen, sorted(seen, key=order.get), seen)
        r = self.check_result(folder, 'done')
        self.assertEqual(r['kind'], 'capabilities')
        self.assertEqual(contract.problems(r['output'], 'kinds/capabilities'), [])
        kinds = [e['type'] for e in events(folder)]
        self.assertEqual(kinds[0], 'accepted')
        self.assertEqual(kinds.count('stage_started'), kinds.count('stage_done'))

    def test_same_job_twice_is_one_job(self):
        folder = self.job('m-twice')
        self.assertEqual(cli('submit', folder)[0], 0)
        code, st, _ = cli('submit', folder)
        self.assertEqual(code, 0)
        self.wait_final(folder)
        self.assertEqual([e['type'] for e in events(folder)].count('accepted'), 1)

    def test_same_id_different_job_is_refused(self):
        folder = self.job('m-conflict')
        self.assertEqual(cli('submit', folder)[0], 0)
        self.wait_final(folder)
        other = self.job('m-conflict', folder=self.folder('m-conflict-2'), priority='urgent')
        code, report, _ = cli('submit', other)
        self.assertEqual(code, 2)
        self.assertIn('job_id_conflict', {p['code'] for p in report['problems']})
        self.assertFalse((other / 'status.json').exists())

    def test_long_path(self):
        deep = self.tmp
        for i in range(6):
            deep = deep / f'a long folder name with spaces and ünïcode {i}'
        deep.mkdir(parents=True, exist_ok=True)
        folder = self.job('m-long', folder=deep)
        self.assertGreater(len(str(folder)), 260)
        self.assertEqual(cli('submit', folder)[0], 0)
        self.wait_final(folder)
        self.check_result(folder, 'done')

    def test_cancel(self):
        folder = self.job('m-cancel', x_test={'stages': 6, 'stage_s': 3})
        self.assertEqual(cli('submit', folder)[0], 0)
        t0 = time.monotonic()
        while time.monotonic() - t0 < 60 and (read(folder / 'status.json') or {}).get('state') != 'running':
            time.sleep(0.2)
        code, st, _ = cli('cancel', folder)
        self.assertEqual(code, 0)
        final, _ = self.wait_final(folder, timeout=60)
        self.assertEqual(final['state'], 'cancelled')
        self.assertLess(time.monotonic() - t0, 60)
        r = self.check_result(folder, 'cancelled')
        self.assertEqual(r['error']['code'], 'cancelled')

    def test_cancel_by_file(self):
        folder = self.job('m-cancel-file', x_test={'stages': 6, 'stage_s': 3})
        self.assertEqual(cli('submit', folder)[0], 0)
        (folder / 'cancel').write_text('', encoding='utf-8')
        final, _ = self.wait_final(folder, timeout=60)
        self.assertEqual(final['state'], 'cancelled')

    def test_crash_resumes(self):
        folder = self.job('m-crash', x_test={'stages': 3, 'stage_s': 0.6, 'crash_at': 2})
        self.assertEqual(cli('submit', folder)[0], 0)
        final, _ = self.wait_final(folder, timeout=120)
        r = self.check_result(folder, 'done')
        kinds = [e['type'] for e in events(folder)]
        self.assertIn('interrupted', kinds)
        self.assertIn('resumed', kinds)
        self.assertGreaterEqual(r['attempts'], 2)
        started = [e['stage'] for e in events(folder) if e['type'] == 'stage_started']
        self.assertEqual(started.count('x_wait_1'), 1, 'a finished stage is not run again')

    def test_crashing_every_time_fails_cleanly(self):
        folder = self.job('m-crash-always', x_test={'stages': 2, 'stage_s': 0.4, 'crash_at': 1, 'crash_always': True},
                          max_attempts=2)
        self.assertEqual(cli('submit', folder)[0], 0)
        final, _ = self.wait_final(folder, timeout=120)
        r = self.check_result(folder, 'failed')
        self.assertEqual(r['error']['code'], 'interrupted_too_often')
        self.assertEqual(r['error']['retry'], 'yes')

    def test_failure_is_structured_and_retry_works(self):
        folder = self.job('m-fail', x_test={'stages': 2, 'stage_s': 0.2, 'fail': 'render_failed', 'fail_at': 2})
        self.assertEqual(cli('submit', folder)[0], 0)
        self.wait_final(folder)
        r = self.check_result(folder, 'failed')
        self.assertEqual(r['error']['code'], 'render_failed')
        self.assertIn(r['error']['retry'], ('yes', 'after', 'after_change', 'no'))
        self.assertTrue(r['error']['message'])
        code, st, err = cli('retry', folder)
        self.assertEqual(code, 0, err or st)
        self.wait_final(folder)
        self.assertTrue(list((folder / 'history').glob('result-*.json')))

    def test_lanes(self):
        blocker = self.job('l-blocker', x_test={'stages': 1, 'stage_s': 4})
        self.assertEqual(cli('submit', blocker)[0], 0)
        t0 = time.monotonic()
        while time.monotonic() - t0 < 60 and (read(blocker / 'status.json') or {}).get('state') != 'running':
            time.sleep(0.1)
        slow = {'stages': 1, 'stage_s': 1.2}          # event times are to the second: each job outlasts one
        a = self.job('l-normal-a', priority='normal', x_test=slow)
        b = self.job('l-urgent', priority='urgent', x_test=slow)
        c = self.job('l-channel', priority='channel', x_test=slow)
        for f in (a, b, c):
            self.assertEqual(cli('submit', f)[0], 0)
        code, st, _ = cli('status', b)
        self.assertEqual(st['queue']['position'], 1, st)
        code, st, _ = cli('status', c)
        self.assertEqual(st['priority'], 'normal')
        self.assertEqual(st['state'], 'queued')
        self.assertGreaterEqual(st['queue']['position'], 2)
        for f in (blocker, a, b, c):
            self.wait_final(f, timeout=120)
        started = {f.name: next(e['time'] for e in events(f) if e['type'] == 'started') for f in (a, b, c)}
        self.assertLess(started['l-urgent'], started['l-normal-a'])
        self.assertLessEqual(started['l-normal-a'], started['l-channel'])

    def test_versions_and_unknown_fields(self):
        newer = self.job('ver-minor', contract_version='1.9', new_field={'a': 1}, x_mine='kept')
        code, report, _ = cli('validate', newer)
        self.assertEqual(code, 0, report)
        fields = [w.get('field') for w in report['warnings']]
        self.assertIn('new_field', fields)
        self.assertNotIn('x_mine', fields)
        self.assertEqual(cli('submit', newer)[0], 0)
        self.wait_final(newer)
        self.check_result(newer, 'done')

    def test_capabilities_command(self):
        code, caps, err = cli('capabilities')
        self.assertEqual(code, 0, err)
        self.assertEqual(contract.problems(caps, 'kinds/capabilities'), [])
        self.assertEqual(caps['contract_version'].split('.')[0], '1')
        self.assertTrue(caps['kinds']['capabilities']['available'])

    def test_inbox(self):
        inbox = Path(cli('capabilities')[1]['entry_points']['inbox'])
        target = self.tmp / 'inbox-job'
        job = {'contract_version': '1.0', 'job_id': 'm-inbox', 'kind': 'capabilities', 'inputs': {},
               'output_dir': str(target)}
        (inbox / 'm-inbox.json').write_text(json.dumps(job), encoding='utf-8')
        code, st, err = cli('status', 'm-inbox')
        self.assertEqual(code, 0, err or st)
        wait_until((inbox / 'm-inbox.json.taken').exists)
        self.assertTrue((inbox / 'm-inbox.json.taken').exists(), sorted(p.name for p in inbox.iterdir()))
        self.assertFalse(list(inbox.glob('m-inbox.json.claim-*')))
        self.wait_final(target)
        self.check_result(target, 'done')


class Kinds(Base):
    """Every kind, as the examples describe it (the fake runs them all; letitedit only those it lists)."""

    def setUp(self):
        caps = cli('capabilities')[1]
        self.available = {k for k, v in caps['kinds'].items() if v.get('available')}

    def run_kind(self, folder, state='done'):
        code, out, err = cli('run', folder, timeout=300)
        self.assertEqual(code, {'done': 0, 'failed': 1, 'cancelled': 3}[state], err or out)
        return self.check_result(folder, state)

    def test_every_kind_on_its_example(self):
        if CONFIG['target'] != 'fake':
            self.skipTest('the real letitedit runs only the kinds its capabilities list (part 2: capabilities)')
        simple = {'capabilities': 'capabilities/job.json', 'index': 'index/job.json', 'match': 'match/job.json',
                  'inspect': 'inspect/job.json', 'still': 'still/job.json', 'conform': 'conform/job.json',
                  'learn': 'learn/job.json', 'batch_shorts': 'batch_shorts/job.json'}
        for kind, name in simple.items():
            with self.subTest(kind=kind):
                r = self.run_kind(self._from_example(name, f'k-{kind}'))
                self.assertEqual(contract.problems(r['output'], f'kinds/{kind}'), [])
        preview = self.run_kind(self._from_example('short/job-preview.json', 'k-preview'))
        self.assertEqual(preview['tier'], 'preview')
        final = self._from_example('short/job-final.json', 'k-final', from_job='k-preview')
        r = self.run_kind(final)
        stages = [e['stage'] for e in events(final) if e['type'] == 'stage_started']
        self.assertNotIn('log', stages)
        self.assertNotIn('story', stages)
        self.assertTrue(r['output']['files'])
        rev = self.run_kind(self._from_example('revise/job.json', 'k-revise', from_job='k-final'))
        self.assertEqual(rev['output']['revision_of'], 'k-final')
        retext = self._from_example('retext/job.json', 'k-retext', from_job='k-revise')
        data = read(retext / 'job.json')
        data['inputs']['changes'].append({'id': 'no-such-item', 'text': 'x'})
        data['inputs']['changes'].append({'id': 'txt-001', 'text': 'A text far longer than its box can hold'})
        (retext / 'job.json').write_text(json.dumps(data), encoding='utf-8')
        r = self.run_kind(retext)
        applied = {a['id'] + ':' + a['status'] for a in r['output']['applied']}
        self.assertIn('no-such-item:refused', applied)
        self.assertNotIn('ai', r['cost'])
        hooks = self.run_kind(self._from_example('hooks/job.json', 'k-hooks', from_job='k-final'))
        self.assertTrue(hooks['output']['candidates'])
        batch = read(self.folder('k-batch_shorts') / 'result.json')
        self.assertEqual(len(batch['output']['items']), 3)
        item = read(self.folder('k-batch_shorts') / 'items' / 'idea-0193' / 'result.json')
        self.assertEqual(contract.problems(item, 'result'), [])
        preview_rev = self.run_kind(self._from_example('revise/job.json', 'k-revise-preview', from_job='k-preview'))
        self.assertEqual(preview_rev['tier'], 'preview')
        self.assertEqual(preview_rev['output']['files'], [])

    def test_final_cannot_change_the_preview(self):
        if CONFIG['target'] != 'fake':
            self.skipTest('needs the short kind')
        self.run_kind(self._from_example('short/job-preview.json', 'k-preview-2'))
        bad = self._from_example('short/job-final.json', 'k-final-bad', from_job='k-preview-2')
        data = read(bad / 'job.json')
        data['inputs']['look_id'] = 'clean'
        (bad / 'job.json').write_text(json.dumps(data), encoding='utf-8')
        code, report, _ = cli('validate', bad)
        self.assertEqual(code, 2)
        self.assertIn('from_job_unusable', {p['code'] for p in report['problems']})


class Contract11(Base):
    """What contract 1.1 added or settled (T265), one test per decision."""

    PRESETS = {'youtube_shorts', 'tiktok', 'instagram_reels', 'facebook_reels', 'youtube', 'x', 'instagram_story',
               'facebook_story', 'tiktok_photo', 'instagram_feed', 'facebook_feed'}

    def test_version_is_1_8_and_older_jobs_still_run(self):
        self.assertEqual(contract.CONTRACT_VERSION, '1.8')
        jobs = [self.job('v11-old'), self.job('v11-new', contract_version='1.1'),
                self.job('v12-new', contract_version='1.2'), self.job('v13-new', contract_version='1.3'),
                self.job('v14-new', contract_version='1.4'), self.job('v15-new', contract_version='1.5'),
                self.job('v16-new', contract_version='1.6'), self.job('v17-new', contract_version='1.7')]
        for folder in jobs:
            self.assertEqual(cli('submit', folder)[0], 0)
        for folder in jobs:
            self.wait_final(folder)
            r = self.check_result(folder, 'done')
            self.assertEqual(r['contract_version'], '1.7')  # unchanged capabilities envelope for older readers

    def test_the_four_open_lists_take_new_values_and_the_fixed_ones_do_not(self):
        ok = read(contract.EXAMPLES / 'short' / 'result-final.json')
        r = copy.deepcopy(ok)
        r['provenance']['assets'][0]['kind'] = 'a_kind_from_1_9'
        r['outputs'][0]['role'] = 'a_role_from_1_9'
        self.assertEqual(contract.problems(r, 'result'), [])
        ev = {'contract_version': '1.9', 'job_id': 'x', 'seq': 1, 'time': '2026-11-19T10:00:00-08:00',
              'type': 'an_event_from_1_9'}
        self.assertEqual(contract.problems(ev, 'event'), [])
        st = read(contract.EXAMPLES / 'short' / 'status-running.json')
        st['waiting_on'] = {'what': 'a_wait_from_1_9', 'since': '2026-11-19T10:00:00-08:00'}
        self.assertEqual(contract.problems(st, 'status'), [])
        fixed = copy.deepcopy(ok)
        fixed['state'] = 'paused'                       # states are a fixed list
        self.assertNotEqual(contract.problems(fixed, 'result'), [])
        fixed = copy.deepcopy(ok)
        fixed['rules'][0]['status'] = 'maybe'           # rule statuses too
        self.assertNotEqual(contract.problems(fixed, 'result'), [])
        text = (CONTRACT / 'CONTRACT.md').read_text(encoding='utf-8')
        for name in ('event `type`', '`waiting_on.what`', 'asset `kind`', 'output `role`'):
            self.assertIn(name, text)

    def test_a_cancel_file_before_the_claim_ends_it_cancelled_at_once_and_retry_runs_it(self):
        folder = self.job('c11-before', x_test={'stages': 2, 'stage_s': 0.2})
        (folder / 'cancel').write_text('', encoding='utf-8')
        code, st, err = cli('submit', folder)
        self.assertEqual(code, 0, err or st)
        self.assertEqual(st['state'], 'cancelled', st)
        r = self.check_result(folder, 'cancelled')
        self.assertEqual((r['error']['code'], r['error']['retry'], r['outputs']), ('cancelled', 'yes', []))
        kinds = [e['type'] for e in events(folder)]
        self.assertNotIn('started', kinds)
        self.assertEqual(kinds[0], 'accepted')
        # A later job finishing gives the worker its turn without assuming how much CPU it gets in one second.
        barrier = self.job('c11-before-barrier')
        cli('submit', barrier)
        self.wait_final(barrier)
        self.assertEqual(read(folder / 'result.json')['state'], 'cancelled')
        self.assertNotIn('started', [e['type'] for e in events(folder)])
        code, st, err = cli('retry', folder)            # the person's choice: it runs now
        self.assertEqual(code, 0, err or st)
        self.wait_final(folder)
        self.check_result(folder, 'done')

    def test_cancel_takes_an_inbox_job_letitedit_has_not_claimed(self):
        inbox = Path(cli('capabilities')[1]['entry_points']['inbox'])
        target = self.tmp / 'c11-inbox-job'
        job = {'contract_version': '1.1', 'job_id': 'c11-inbox', 'kind': 'capabilities', 'inputs': {},
               'output_dir': str(target), 'x_test': {'stages': 6, 'stage_s': 2}}
        (inbox / 'c11-inbox.json').write_text(json.dumps(job), encoding='utf-8')
        code, st, err = cli('cancel', 'c11-inbox')
        self.assertEqual(code, 0, err or st)
        final, _ = self.wait_final(target, timeout=60)
        self.assertEqual(final['state'], 'cancelled')
        r = self.check_result(target, 'cancelled')
        self.assertEqual(r['error']['code'], 'cancelled')
        wait_until((inbox / 'c11-inbox.json.taken').exists)
        self.assertTrue((inbox / 'c11-inbox.json.taken').exists(), sorted(p.name for p in inbox.iterdir()))

    def test_capabilities_lists_every_preset_with_its_cap(self):
        caps = cli('capabilities')[1]
        ids = {p['id'] for p in caps['platforms']}
        self.assertTrue(self.PRESETS <= ids, self.PRESETS - ids)
        example = {p['id'] for p in read(contract.EXAMPLES / 'capabilities' / 'result.json')['output']['platforms']}
        self.assertEqual(example, self.PRESETS)
        caps_by = {p['id']: p.get('max_bytes') for p in caps['platforms']}
        for pid, most in (('instagram_reels', 300_000_000), ('instagram_story', 100_000_000), ('x', 512_000_000),
                          ('facebook_reels', 1_000_000_000), ('facebook_story', 1_000_000_000),
                          ('facebook_feed', 1_000_000_000), ('instagram_feed', 300_000_000)):
            self.assertIsNotNone(caps_by[pid], pid)
            self.assertLessEqual(caps_by[pid], most, pid)

    def test_ai_limit_always_says_when_to_retry(self):
        folder = self.job('c11-ai-limit', x_test={'stages': 1, 'stage_s': 0.1, 'fail': 'ai_limit', 'fail_at': 1})
        self.assertEqual(cli('submit', folder)[0], 0)
        self.wait_final(folder)
        r = self.check_result(folder, 'failed')
        self.assertEqual((r['error']['code'], r['error']['retry']), ('ai_limit', 'after'))
        self.assertEqual(r['error']['retry_after_s'], 3600)
        bad = copy.deepcopy(r)
        del bad['error']['retry_after_s']
        self.assertNotEqual(contract.problems(bad, 'result'), [])

    def test_the_first_status_is_queued_or_running_and_starts_with_accepted(self):
        folder = self.job('c11-first', x_test={'stages': 2, 'stage_s': 0.5})
        code, st, err = cli('submit', folder)
        self.assertEqual(code, 0, err or st)
        self.assertIn(st['state'], ('queued', 'running'))
        self.assertEqual([e['type'] for e in events(folder)][:2], ['accepted', 'queued'])
        self.wait_final(folder)

    def test_the_header_says_what_runs(self):
        text = (CONTRACT / 'CONTRACT.md').read_text(encoding='utf-8')
        head = text.split('## 1.')[0]
        self.assertIn(f'version {contract.CONTRACT_VERSION}', head)
        self.assertNotIn('draft', head.lower())
        self.assertNotIn('Nothing here runs yet', head)
        self.assertIn('capabilities', head)

    # ---------------------------------------------------------------- the making kinds (the fake answers them now)

    def _example_job(self, name, job_id, **changes):
        if CONFIG['target'] != 'fake':
            self.skipTest("these use the fake's examples and steering; the real Short is RealShort, the real "
                          'index is Contract12')
        return self._from_example(name, job_id, **changes)

    def run_job(self, folder, state='done'):
        code, out, err = cli('run', folder, timeout=300)
        self.assertEqual(code, {'done': 0, 'failed': 1, 'cancelled': 3}[state], err or out)
        return self.check_result(folder, state)

    @staticmethod
    def overlay_items(r):
        return {t['overlay']['from']: t for t in r.get('text_items') or [] if 'overlay' in t}

    def test_overlay_text_on_a_short_preview_final_and_revise(self):
        preview = self.run_job(self._example_job('short/job-preview.json', 'o11-preview'))
        items = self.overlay_items(preview)
        self.assertEqual(set(items), {'inputs.overlay_text.0', 'inputs.overlay_text.1'})
        handle, ai_line = items['inputs.overlay_text.0'], items['inputs.overlay_text.1']
        self.assertEqual([f.get('proxy') for f in handle['overlay']['files']], [True])     # a preview: its proxy
        self.assertTrue(handle['overlay']['files'][0]['applied'])
        self.assertFalse(ai_line['overlay']['files'][0]['applied'])                          # no AI media in it
        final = self.run_job(self._example_job('short/job-final.json', 'o11-final', from_job='o11-preview'))
        items = self.overlay_items(final)                                                   # carried to the final
        per = {f['platform']: f for f in items['inputs.overlay_text.1']['overlay']['files']}
        self.assertEqual(set(per), {f['platform'] for f in final['output']['files']})
        others = [p for p in per if p not in ('facebook_reels', 'facebook_story')]
        self.assertTrue(others, per)
        for p in others:
            self.assertEqual((per[p]['applied'], per[p]['why']), (False, "not one of this item's platforms"))
        self.assertFalse(per['facebook_reels']['applied'])
        self.assertIn('no AI-made', per['facebook_reels']['why'])
        self.assertTrue(all(f['applied'] for f in items['inputs.overlay_text.0']['overlay']['files']))
        rev = self.run_job(self._example_job('revise/job.json', 'o11-revise', from_job='o11-final'))
        self.assertEqual(set(self.overlay_items(rev)), {'inputs.overlay_text.0', 'inputs.overlay_text.1'})
        own = self._example_job('revise/job.json', 'o11-revise-own', from_job='o11-final')
        data = read(own / 'job.json')
        data['inputs']['overlay_text'] = [{'text': 'New words'}]
        (own / 'job.json').write_text(json.dumps(data), encoding='utf-8')
        r = self.run_job(own)
        self.assertEqual([t['text'] for t in self.overlay_items(r).values()], ['New words'])

    def test_overlay_ai_generated_media_applies_when_the_result_holds_ai_media(self):
        folder = self._example_job('short/job-preview.json', 'o11-ai-preview',
                                   x_test={'ai_media': True})
        data = read(folder / 'job.json')
        data['inputs']['tier'] = 'final'
        data['inputs']['platforms'] = ['facebook_reels', 'tiktok']
        (folder / 'job.json').write_text(json.dumps(data), encoding='utf-8')
        r = self.run_job(folder)
        per = {f['platform']: f for f in self.overlay_items(r)['inputs.overlay_text.1']['overlay']['files']}
        self.assertTrue(per['facebook_reels']['applied'], per)
        self.assertIn('generated picture', per['facebook_reels']['why'])
        self.assertFalse(per['tiktok']['applied'])
        self.assertEqual(self.overlay_items(r)['inputs.overlay_text.1']['platforms'], ['facebook_reels'])

    def test_overlay_text_on_a_still_and_per_batch_idea(self):
        still = self.run_job(self._example_job('still/job.json', 'o11-still'))
        items = self.overlay_items(still)
        self.assertEqual({f['platform'] for t in items.values() for f in t['overlay']['files']}, {'instagram_story'})
        self.assertTrue(all(t['editable'] == 'remake' for t in items.values()))
        batch = self._example_job('batch_shorts/job.json', 'o11-batch')
        self.run_job(batch)
        first = read(batch / 'items' / 'idea-0193' / 'result.json')
        second = read(batch / 'items' / 'idea-0194' / 'result.json')
        self.assertEqual(set(self.overlay_items(first)), {'inputs.overlay_text.0', 'inputs.ideas.0.overlay_text.0'})
        self.assertEqual(set(self.overlay_items(second)), {'inputs.overlay_text.0'})

    def test_overlay_items_are_checked(self):
        folder = self._example_job('short/job-preview.json', 'o11-bad-overlay')
        data = read(folder / 'job.json')
        data['inputs']['overlay_text'] = [{'text': 'x', 'platforms': ['no_such_platform']}, {'placement': 'top'}]
        (folder / 'job.json').write_text(json.dumps(data), encoding='utf-8')
        code, report, _ = cli('validate', folder)
        self.assertEqual(code, 2)
        self.assertIn('invalid_job', {p['code'] for p in report['problems']})          # an item without text
        data['inputs']['overlay_text'] = [{'text': 'x', 'platforms': ['no_such_platform']}]
        (folder / 'job.json').write_text(json.dumps(data), encoding='utf-8')
        code, report, _ = cli('validate', folder)
        self.assertEqual({p['code'] for p in report['problems']}, {'platform_unknown'})
        self.assertEqual(report['problems'][0]['field'], 'inputs.overlay_text.0.platforms.0')

    def test_revise_takes_a_still_and_returns_a_still(self):
        self.run_job(self._example_job('still/job.json', 'r11-still'))
        rev = self._example_job('revise/job-still.json', 'r11-still-rev', from_job='r11-still')
        r = self.run_job(rev)
        self.assertEqual(r['kind'], 'revise')
        self.assertNotIn('choices', r)
        self.assertNotIn('review', r)
        self.assertTrue(r['output']['sets'])
        self.assertEqual(r['output']['revision_of'], 'r11-still')
        self.assertEqual(len(r['output']['changes']), 2)
        self.assertEqual(contract.problems(r['output'], 'kinds/revise'), [])
        self.assertEqual({f.get('platform') for t in self.overlay_items(r).values() for f in t['overlay']['files']},
                         {'instagram_story'})                    # the still's overlay items, carried over
        again = self.run_job(self._example_job('revise/job-still.json', 'r11-still-rev2', from_job='r11-still-rev'))
        self.assertTrue(again['output']['sets'])
        tiered = self._example_job('revise/job-still.json', 'r11-still-tier', from_job='r11-still')
        data = read(tiered / 'job.json')
        data['inputs']['tier'] = 'final'
        (tiered / 'job.json').write_text(json.dumps(data), encoding='utf-8')
        code, report, _ = cli('validate', tiered)
        self.assertEqual(code, 2)
        self.assertIn('inputs.tier', {p['field'] for p in report['problems']})

    def test_a_final_from_a_preview_keeps_1_0_acceptance(self):
        """B1 of T265's review: 1.0's acceptance is kept. The five fields are what a final changes; look_id, sources
        and idea stay refused; any other input is accepted, kept, not applied and named (input_ignored); an unknown one
        is named field_ignored, as always."""
        preview = self.run_job(self._example_job('short/job-preview.json', 'f11-preview'))
        five = self._example_job('short/job-final.json', 'f11-final', from_job='f11-preview')
        data = read(five / 'job.json')
        data['inputs'].update(rules=[], platforms=['tiktok'], deliver={'post_text': True}, notes_for_final='Louder.')
        (five / 'job.json').write_text(json.dumps(data), encoding='utf-8')
        code, report, _ = cli('validate', five)
        self.assertEqual((code, report['warnings']), (0, []), report)
        for keep in ({'look_id': 'clean'}, {'idea': {'idea_id': 'x'}}, {'sources': {'none': True}}):
            bad = self._example_job('short/job-final.json', 'f11-final-bad', from_job='f11-preview')
            data = read(bad / 'job.json')
            data['inputs'].update(keep)
            (bad / 'job.json').write_text(json.dumps(data), encoding='utf-8')
            code, report, _ = cli('validate', bad)
            self.assertEqual(code, 2, keep)
            self.assertIn('from_job_unusable', {p['code'] for p in report['problems']}, keep)
        # a 1.0 final with captions: accepted, run, the captions named and not applied
        old = self._example_job('short/job-final.json', 'f11-final-captions', from_job='f11-preview',
                                contract_version='1.0')
        data = read(old / 'job.json')
        data['inputs']['captions'] = 'look'
        data['inputs']['overlay_text'] = [{'text': 'Not applied on a final'}]
        (old / 'job.json').write_text(json.dumps(data), encoding='utf-8')
        code, report, _ = cli('validate', old)
        self.assertEqual(code, 0, report)
        named = {(w['code'], w['field']) for w in report['warnings']}
        self.assertEqual(named, {('input_ignored', 'inputs.captions'), ('input_ignored', 'inputs.overlay_text')})
        r = self.run_job(old)
        st = read(old / 'status.json')
        self.assertIn(('input_ignored', 'inputs.captions'), {(w['code'], w.get('field')) for w in st['warnings']})
        self.assertNotIn('Not applied on a final', [t['text'] for t in r['text_items']])
        self.assertEqual({t['overlay']['from'] for t in self.overlay_items(r).values()},
                         {t['overlay']['from'] for t in self.overlay_items(preview).values()})
        # a 1.0 final with an input this version doesn't know: accepted, named field_ignored
        unknown = self._example_job('short/job-final.json', 'f11-final-unknown', from_job='f11-preview',
                                    contract_version='1.0')
        data = read(unknown / 'job.json')
        data['inputs']['from_1_9'] = {'a': 1}
        (unknown / 'job.json').write_text(json.dumps(data), encoding='utf-8')
        code, report, _ = cli('validate', unknown)
        self.assertEqual(code, 0, report)
        self.assertEqual({(w['code'], w['field']) for w in report['warnings']}, {('field_ignored', 'inputs.from_1_9')})
        self.run_job(unknown)

    def test_an_idea_title_is_part_of_the_contract(self):
        folder = self._example_job('short/job-preview.json', 'idea-title')
        code, report, _ = cli('validate', folder)
        self.assertEqual(code, 0, report)
        self.assertNotIn('inputs.idea.title', [w.get('field') for w in report['warnings']])
        self.assertTrue(read(folder / 'job.json')['inputs']['idea']['title'])

    def test_a_still_frame_is_one_frame(self):
        r = read(contract.EXAMPLES / 'still' / 'result.json')
        frames = [s for s in r['provenance']['sources'] if s['role'] in ('still_frame', 'photo')]
        self.assertTrue(frames)
        self.assertTrue(all(s['in'] == s['out'] for s in frames))
        self.assertIn('in == out', json.dumps(contract.schema('common')))


class Contract12(Base):
    """What contract 1.2 added: the index's moment fields, which a 1.1 reader takes as fields it ignores."""

    FIELDS = ('shot', 'sound', 'subjects', 'setting', 'energy', 'b_roll_fit', 'best_frame_s')
    MOMENT = 'kinds/index.schema.json#/$defs/moment_record'

    @staticmethod
    def validator_1_1(ref):
        """A validator of the frozen 1.1 schemas (tests/schemas-1.1): what a 1.1 reader checks."""
        from jsonschema import Draft202012Validator
        from referencing import Registry, Resource
        reg = Registry()
        for f in sorted((Path(__file__).resolve().parent / 'schemas-1.1').rglob('*.schema.json')):
            doc = json.loads(f.read_text(encoding='utf-8-sig'))
            reg = reg.with_resource(doc['$id'], Resource.from_contents(doc))
        return Draft202012Validator({'$ref': contract.BASE + ref}, registry=reg)

    @staticmethod
    def moments(path):
        return [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines() if line.strip()]

    @staticmethod
    def errors(doc, ref):
        """The messages where doc doesn't match a definition of the 1.2 schemas (ref: '<file>#/$defs/<name>')."""
        return [e.message for e in contract._validator(contract.BASE + ref).iter_errors(doc)]

    def check_moment(self, m):
        self.assertEqual(self.errors(m, self.MOMENT), [], m.get('moment_id'))

    def test_the_example_moment_has_the_new_fields_with_confidence_and_how(self):
        m = self.moments(contract.EXAMPLES / 'index' / 'moments.jsonl')[0]
        for f in self.FIELDS:
            self.assertIn(f, m)
        values = [m['shot']['framing'], m['shot']['camera'], m['energy'], m['b_roll_fit'], m['best_frame_s'],
                  m['sound']['speech'], m['sound']['music'], m['sound']['ambient'], *m['sound']['events'],
                  *m['subjects'], *m['setting'].values()]
        for v in values:
            self.assertIn('value', v)
            self.assertTrue(0 <= v['confidence'] <= 1, v)
            self.assertIn('how', v)
        self.assertEqual(set(m['setting']), {'indoors_outdoors', 'place_kind', 'time_of_day'})   # never a place name
        self.check_moment(m)
        bad = json.loads(json.dumps(m))
        bad['energy']['confidence'] = 1.5
        self.assertNotEqual(self.errors(bad, self.MOMENT), [])

    def test_a_1_1_reader_ignores_the_new_fields(self):
        doc = json.loads((Path(__file__).resolve().parent / 'schemas-1.1' / 'kinds' / 'index.schema.json')
                         .read_text(encoding='utf-8'))
        self.assertNotIn('shot', doc['$defs']['moment_record']['properties'])     # it really is 1.1's
        for m in self.moments(contract.EXAMPLES / 'index' / 'moments.jsonl'):
            errors = self.validator_1_1(self.MOMENT).iter_errors(m)
            self.assertEqual([e.message for e in errors], [], m['moment_id'])
        # a whole 1.2 index result, a 1.2 Short result and 1.2's new codes, read with 1.1's schemas
        old_result = self.validator_1_1('result.schema.json')
        r = read(contract.EXAMPLES / 'index' / 'result.json')
        self.assertEqual(r['contract_version'], '1.2')
        self.assertEqual([e.message for e in old_result.iter_errors(r)], [])
        short = read(contract.EXAMPLES / 'short' / 'result-final.json')
        short['contract_version'] = '1.2'
        short['output']['files'][0]['tonemapped'] = True
        self.assertEqual([e.message for e in old_result.iter_errors(short)], [])
        failed = read(contract.EXAMPLES / 'short' / 'result-failed.json')
        failed['contract_version'] = '1.2'
        failed['error']['code'] = 'hdr_not_supported'
        self.assertEqual([e.message for e in old_result.iter_errors(failed)], [])

    def test_the_fixed_list_grew_only_where_the_change_log_says(self):
        short = read(contract.EXAMPLES / 'short' / 'result-final.json')
        short['output']['files'][0] = {'platform': 'youtube', 'status': 'refused', 'reason': 'shape_differs',
                                       'message': 'YouTube is 1920x1080; this Short is 1080x1920.'}
        out = 'kinds/short.schema.json#/$defs/output'
        self.assertEqual(self.errors(short['output'], out), [])
        short['output']['files'][0]['reason'] = 'a_reason_from_1_9'
        self.assertNotEqual(self.errors(short['output'], out), [])
        self.assertNotEqual([e.message for e in self.validator_1_1(out).iter_errors(
            dict(short['output'], files=[dict(short['output']['files'][0], reason='shape_differs')]))], [],
            "1.1's fixed list didn't have shape_differs")
        log = (CONTRACT / 'CONTRACT.md').read_text(encoding='utf-8').split('## 10. Change log')[1]
        entry = log.split('**1.2**')[1].split('**1.1**')[0]
        for word in ('shape_differs', 'hdr_not_supported', 'hdr_not_delivered', 'tonemapped', 'vision', 'counts',
                     *self.FIELDS):
            self.assertIn(word, entry)

    def test_vision_is_a_step_and_not_in_the_default(self):
        job = read(contract.EXAMPLES / 'index' / 'job.json')
        job['inputs']['steps'] = ['files', 'moments', 'vision']
        self.assertEqual(self.errors(job['inputs'], 'kinds/index.schema.json#/$defs/inputs'), [])
        job['inputs']['steps'] = ['files', 'sharpen']
        self.assertNotEqual(self.errors(job['inputs'], 'kinds/index.schema.json#/$defs/inputs'), [])
        self.assertIn('all but `vision`', (CONTRACT / 'CONTRACT.md').read_text(encoding='utf-8'))

    def test_an_index_hands_out_the_moment_fields(self):
        if CONFIG['target'] == 'fake':
            folder = self._from_example('index/job.json', 'i12-index')
        else:
            if os.environ.get('STUDIO_CONTRACT_AI') != '1':
                self.skipTest('runs speech and perception models on a real letitedit: set STUDIO_CONTRACT_AI=1')
            footage = self.folder('i12-footage')
            for name in ('talk-30s.mp4', 'broll-5s.mp4'):
                src = Path(os.environ.get('LETITEDIT_ROOT') or BRIDGE.parent) / 'test-footage' / 'quick' / name
                if not src.is_file():
                    self.skipTest("needs letitedit's own test footage (test-footage/quick)")
                shutil.copy2(src, footage / name)
            folder = self.job('i12-index', kind='index', inputs={'folders': [str(footage)]})
        code, out, err = cli('run', folder, timeout=1800)
        self.assertEqual(code, 0, err or out)
        r = self.check_result(folder, 'done')
        self.assertEqual(self.errors(r['output'], 'kinds/index.schema.json#/$defs/output'), [])
        current = [m for m in self.moments(Path(folder) / r['output']['moments']) if m['state'] == 'current']
        self.assertTrue(current)
        for m in current:
            self.check_moment(m)
        with_fields = [m for m in current if 'energy' in m and 'b_roll_fit' in m and 'best_frame_s' in m]
        self.assertTrue(with_fields, current[:2])
        st = read(Path(folder) / 'status.json')                 # 1.2: the counts of files and minutes
        self.assertEqual(self.errors(st, 'status.schema.json'), [])
        c = st.get('counts') or {}
        self.assertEqual((c.get('stage'), c.get('files_done')), ('moments', c.get('files_total')), st)
        self.assertGreater(c['files_total'], 0)
        self.assertGreater(c['footage_min_total'], 0)
        bad = dict(st, counts={'stage': 'moments', 'files_done': -1, 'files_total': 2})
        self.assertNotEqual(self.errors(bad, 'status.schema.json'), [])
        if CONFIG['target'] != 'fake':
            for m in with_fields:
                self.assertIn('speech', m.get('sound') or {})
            skipped = {x['step'] for x in r['output'].get('steps_skipped') or []}
            self.assertIn('vision', skipped)                # not asked for: the result says those fields wait

    # ---------------------------------------------------------------- retext of a still, and its AI provenance (1.2)

    def _retext_job(self, name, job_id, from_job, changes=None):
        if CONFIG['target'] != 'fake':
            self.skipTest('retext is not switched on in a real letitedit yet; the fake answers it')
        folder = self._from_example(name, job_id, from_job=from_job)
        if changes is not None:
            data = read(folder / 'job.json')
            data['inputs']['changes'] = changes
            (folder / 'job.json').write_text(json.dumps(data), encoding='utf-8')
        return folder

    def run_job(self, folder, state='done'):
        code, out, err = cli('run', folder, timeout=300)
        self.assertEqual(code, {'done': 0, 'failed': 1, 'cancelled': 3}[state], err or out)
        return self.check_result(folder, state)

    @staticmethod
    def ai_line(r):
        return next(t for t in r['text_items'] if (t.get('overlay') or {}).get('if') == ['ai_generated_media'])

    def test_a_still_retext_returns_a_still_and_keeps_its_ai_provenance(self):
        if CONFIG['target'] != 'fake':
            self.skipTest('retext is not switched on in a real letitedit yet; the fake answers it')
        # the still at the retext's own version (1.2), so its font licence reads the same in both (contract 1.6)
        still = self._from_example('still/job.json', 'x12-still', x_test={'ai_media': True}, contract_version='1.2')
        data = read(still / 'job.json')
        data['inputs']['overlay_text'] = [{'text': 'Made with AI images', 'placement': 'bottom',
                                           'if': ['ai_generated_media']}]
        (still / 'job.json').write_text(json.dumps(data), encoding='utf-8')
        before = self.run_job(still)
        ai_id = self.ai_line(before)['id']
        text_id = next(t['id'] for t in before['text_items'] if 'overlay' not in t)
        folder = self._retext_job('retext/job-still.json', 'x12-still-t1', 'x12-still',
                                  changes=[{'id': text_id, 'text': 'Roof or engine?'}, {'id': ai_id,
                                                                                         'text': 'Made with AI'}])
        r = self.run_job(folder)
        self.assertEqual(r['kind'], 'retext')
        self.assertTrue(r['output']['sets'])
        self.assertEqual(r['output']['files'], [])                       # what a retext returned in 1.1, kept
        self.assertTrue(r['output']['project'])
        self.assertIn('choices', r)
        self.assertIn('review', r)
        self.assertEqual(self.errors(r['output'], 'kinds/still.schema.json#/$defs/output'), [])
        self.assertEqual(self.errors(r['output'], 'kinds/retext.schema.json#/$defs/output'), [])
        self.assertEqual({a['id']: a['status'] for a in r['output']['applied']},
                         {text_id: 'redrawn', ai_id: 'redrawn'})
        self.assertEqual(r['output']['revision_of'], 'x12-still')
        self.assertTrue(any(o['role'] == 'image' for o in r['outputs']))
        self.assertEqual(r['provenance'], before['provenance'])           # only text changed
        self.assertEqual(r['ai_labels'], before['ai_labels'])
        line = self.ai_line(r)
        self.assertEqual(line['text'], 'Made with AI')                   # the reworded line, still applied
        self.assertTrue(all(f['applied'] for f in line['overlay']['files']), line)
        self.assertIn('generated picture', line['overlay']['files'][0]['why'])
        again = self.run_job(self._retext_job('retext/job-still.json', 'x12-still-t2', 'x12-still-t1',
                                              changes=[{'id': text_id, 'text': 'Engine or roof?'}]))
        self.assertTrue(again['output']['sets'])                         # a retext of a still's retext: a still
        self.assertEqual(self.ai_line(again)['text'], 'Made with AI')
        self.assertEqual((again['output']['files'], again['output']['project']), ([], r['output']['project']))

    def test_a_1_1_caller_reads_a_still_retext_as_before(self):
        if CONFIG['target'] != 'fake':
            self.skipTest('retext is not switched on in a real letitedit yet; the fake answers it')
        self.run_job(self._from_example('still/job.json', 'x11-still', contract_version='1.1'))
        old = self.validator_1_1('result.schema.json')
        first = self.run_job(self._retext_job('retext/job-still.json', 'x11-still-t1', 'x11-still'))
        for name in ('x11-still-t1', 'x11-still-t2'):
            if name == 'x11-still-t2':
                folder = self._retext_job('retext/job-still.json', name, 'x11-still-t1')
                data = read(folder / 'job.json')
                data['contract_version'] = '1.1'
                (folder / 'job.json').write_text(json.dumps(data), encoding='utf-8')
                r = self.run_job(folder)
            else:
                r = first
            self.assertEqual([e.message for e in old.iter_errors(r)], [], name)
            self.assertEqual([e.message for e in self.validator_1_1('kinds/retext.schema.json#/$defs/output')
                              .iter_errors(r['output'])], [], name)
            self.assertEqual(r['choices']['caption_style'], 'none')

    def test_a_video_retext_keeps_its_ai_provenance_so_the_ai_line_applies(self):
        if CONFIG['target'] != 'fake':
            self.skipTest('retext is not switched on in a real letitedit yet; the fake answers it')
        short = self._from_example('short/job-preview.json', 'x12-short', x_test={'ai_media': True})
        data = read(short / 'job.json')
        data['inputs']['tier'] = 'final'
        data['inputs']['platforms'] = ['facebook_reels', 'tiktok']
        (short / 'job.json').write_text(json.dumps(data), encoding='utf-8')
        before = self.run_job(short)
        ai_id = self.ai_line(before)['id']
        r = self.run_job(self._retext_job('retext/job.json', 'x12-short-t1', 'x12-short',
                                          changes=[{'id': ai_id, 'text': 'Made with AI'}]))
        self.assertTrue(any(a.get('kind') == 'generated_picture' and a.get('ai_generated')
                            for a in r['provenance']['assets']), r['provenance'])
        self.assertTrue(r['ai_labels']['generated_picture'])
        line = self.ai_line(r)
        self.assertEqual(line['text'], 'Made with AI')
        per = {f['platform']: f for f in line['overlay']['files']}
        self.assertTrue(per['facebook_reels']['applied'], per)
        self.assertIn('generated picture', per['facebook_reels']['why'])
        self.assertFalse(per['tiktok']['applied'])
        self.assertEqual(self.errors(r['output'], 'kinds/short.schema.json#/$defs/output'), [])

    def test_the_still_retext_example_and_the_change_log(self):
        r = read(contract.EXAMPLES / 'retext' / 'result-still.json')
        self.assertEqual(contract.problems(r, 'result'), [])
        self.assertEqual(self.errors(r['output'], 'kinds/retext.schema.json#/$defs/output'), [])
        self.assertTrue(r['output']['sets'])
        self.assertTrue(self.ai_line(r)['overlay']['files'][0]['applied'])
        video = read(contract.EXAMPLES / 'retext' / 'result.json')
        del video['choices']
        self.assertNotEqual(contract.problems(video, 'result'), [], "a video's retext still returns choices")
        old = self.validator_1_1('result.schema.json')
        self.assertEqual([e.message for e in old.iter_errors(r)], [], 'a 1.1 reader reads the example as before')
        log = (CONTRACT / 'CONTRACT.md').read_text(encoding='utf-8').split('## 10. Change log')[1]
        entry = log.split('**1.2**')[1].split('**1.1**')[0]
        self.assertIn("adds the still's own output", entry)
        self.assertIn('ai_generated_media', entry)
        self.assertIn('additive within major 1', entry)

    # ---------------------------------------------------------------- typical by AI, and a job's AI (1.2)

    def test_typical_answers_for_the_ai_asked(self):
        folder = self._from_example('capabilities/job-ai.json', 'c12-typical')
        code, out, err = cli('run', folder, timeout=300)
        self.assertEqual(code, 0, err or out)
        r = self.check_result(folder, 'done')
        asked = read(folder / 'job.json')['inputs']['ai']
        t = r['output']['typical']
        final = t['short.final']
        self.assertIn(final['match'], ('exact', 'nearest'))
        for k in ('engine', 'model', 'effort'):
            self.assertIn(k, final['ai'])
        if final['match'] == 'nearest':
            self.assertTrue(final['match_note'])
        else:
            self.assertEqual(final['ai']['effort'], asked['effort'])
        self.assertNotIn('match', t['index'], 'a kind that runs no AI has one figure')
        for f in final.get('by_ai') or []:
            self.assertEqual(self.errors(f, 'kinds/capabilities.schema.json#/$defs/typical'), [])
        example = read(contract.EXAMPLES / 'capabilities' / 'result.json')['output']['typical']
        self.assertEqual(example['short.final']['match'], 'nearest')
        bad = dict(read(folder / 'job.json')['inputs'], ai={'engine': 'gemini'})
        self.assertNotEqual(self.errors(bad, 'kinds/capabilities.schema.json#/$defs/inputs'), [])

    def test_a_jobs_ai_overrides_the_persons_choice_and_none_inherits_it(self):
        text = (CONTRACT / 'CONTRACT.md').read_text(encoding='utf-8')
        self.assertIn("A job's `ai` overrides the person's chat choice for that job only", text)
        self.assertIn("inherits the person's chat choice", text)
        if CONFIG['target'] != 'fake':
            self.skipTest('a real Short uses the AI for about half an hour; test_studio_kinds checks the window')
        runs = {}
        for name, ai in (('c12-ai', {'effort': 'high'}), ('c12-no-ai', None)):
            folder = self._from_example('short/job-preview.json', name)
            data = read(folder / 'job.json')
            data.pop('ai', None)
            if ai:
                data['ai'] = ai
            (folder / 'job.json').write_text(json.dumps(data), encoding='utf-8')
            runs[name] = self.run_job(folder)['cost']['ai']
        self.assertEqual(runs['c12-ai']['effort'], 'high')
        self.assertEqual({k: v for k, v in runs['c12-ai'].items() if k != 'effort'},
                         {k: v for k, v in runs['c12-no-ai'].items() if k != 'effort'}, 'the rest is inherited')
        self.assertNotEqual(runs['c12-no-ai']['effort'], 'high', "the person's own effort")



class Contract13(Base):
    """What contract 1.3 added: a review names the checks it couldn't do (not_checked), which a 1.2 reader ignores."""

    REVIEW = 'common.schema.json#/$defs/review'

    @staticmethod
    def validator_1_2(ref):
        """A validator of the frozen 1.2 schemas (tests/schemas-1.2): what a 1.2 reader checks."""
        from jsonschema import Draft202012Validator
        from referencing import Registry, Resource
        reg = Registry()
        for f in sorted((Path(__file__).resolve().parent / 'schemas-1.2').rglob('*.schema.json')):
            doc = json.loads(f.read_text(encoding='utf-8-sig'))
            reg = reg.with_resource(doc['$id'], Resource.from_contents(doc))
        return Draft202012Validator({'$ref': contract.BASE + ref}, registry=reg)

    @staticmethod
    def errors(doc, ref):
        return [e.message for e in contract._validator(contract.BASE + ref).iter_errors(doc)]

    def test_a_review_that_could_not_hear_names_the_check_and_never_reads_ready(self):
        r = read(contract.EXAMPLES / 'short' / 'result-final-unheard.json')
        self.assertEqual(contract.problems(r, 'result'), [])
        review = r['review']
        self.assertEqual(review['verdict'], 'incomplete')
        self.assertEqual([n['check'] for n in review['not_checked']], ['speech'])
        self.assertTrue(review['not_checked'][0]['why'])
        bad = copy.deepcopy(review)
        del bad['not_checked'][0]['why']
        self.assertNotEqual(self.errors(bad, self.REVIEW), [])
        other = copy.deepcopy(review)
        other['not_checked'].append({'check': 'a_check_from_1_9', 'why': 'an open list'})
        self.assertEqual(self.errors(other, self.REVIEW), [])

    def test_a_1_2_reader_ignores_not_checked(self):
        doc = json.loads((Path(__file__).resolve().parent / 'schemas-1.2' / 'common.schema.json')
                         .read_text(encoding='utf-8'))
        self.assertNotIn('not_checked', doc['$defs']['review']['properties'])     # it really is 1.2's
        r = read(contract.EXAMPLES / 'short' / 'result-final-unheard.json')
        self.assertEqual([e.message for e in self.validator_1_2('result.schema.json').iter_errors(r)], [])
        self.assertEqual([e.message for e in self.validator_1_2(self.REVIEW).iter_errors(r['review'])], [])


class Contract14(Base):
    """What contract 1.4 added: a licence is one id from a closed list, with commercial use and a note; a 1.3 reader,
    whose licence id is any string, reads every 1.4 result."""

    LICENCE = 'common.schema.json#/$defs/licence'
    IDS = ['own', 'CC0-1.0', 'public-domain', 'MIT', 'CC-BY-4.0', 'lottie-simple-licence', 'pixabay-content-licence',
           'pexels-licence', 'generated', 'made-by-letitedit', 'written-for-this-video', 'made-on-this-pc',
           'OFL-1.1', 'Apache-2.0', 'Ubuntu-font-1.0', 'unknown']          # 1.6 added the three font ids

    @staticmethod
    def validator_1_3(ref):
        """A validator of the frozen 1.3 schemas (tests/schemas-1.3): what a 1.3 reader checks."""
        from jsonschema import Draft202012Validator
        from referencing import Registry, Resource
        reg = Registry()
        for f in sorted((Path(__file__).resolve().parent / 'schemas-1.3').rglob('*.schema.json')):
            doc = json.loads(f.read_text(encoding='utf-8-sig'))
            reg = reg.with_resource(doc['$id'], Resource.from_contents(doc))
        return Draft202012Validator({'$ref': contract.BASE + ref}, registry=reg)

    @staticmethod
    def errors(doc, ref):
        return [e.message for e in contract._validator(contract.BASE + ref).iter_errors(doc)]

    def test_the_id_is_one_of_a_closed_list(self):
        doc = read(contract.SCHEMAS / 'common.schema.json')
        self.assertEqual(doc['$defs']['licence']['properties']['id']['enum'], self.IDS)
        self.assertEqual(doc['$defs']['licence']['properties']['commercial_use']['enum'],
                         ['allowed', 'allowed_with_credit', 'forbidden', 'unknown'])
        for lid in self.IDS:
            use = 'unknown' if lid == 'unknown' else 'allowed'
            self.assertEqual(self.errors({'id': lid, 'commercial_use': use}, self.LICENCE), [], lid)
        self.assertNotEqual(self.errors({'id': 'letitedit-library', 'commercial_use': 'allowed'}, self.LICENCE), [])
        self.assertNotEqual(self.errors({'id': 'CC0-1.0', 'commercial_use': 'sure'}, self.LICENCE), [])
        self.assertNotEqual(self.errors({'id': 'CC0-1.0'}, self.LICENCE), [])          # commercial_use is always said

    def test_every_licence_in_the_examples_is_in_the_list_and_says_commercial_use(self):
        seen = []

        def walk(node):
            if isinstance(node, dict):
                if isinstance(node.get('licence'), dict):
                    seen.append(node['licence'])
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)
        for f in sorted(contract.EXAMPLES.rglob('result*.json')):
            walk(read(f))
        self.assertGreaterEqual(len(seen), 10)
        for lic in seen:
            self.assertIn(lic['id'], self.IDS)
            self.assertIn('commercial_use', lic, lic)
        credit = [x for x in seen if x.get('attribution_required')]
        self.assertTrue(credit and all(x['attribution_text'] and x['commercial_use'] == 'allowed_with_credit'
                                       for x in credit))
        unknown = [x for x in seen if x['id'] == 'unknown']
        self.assertTrue(unknown and all('attribution_required' not in x and x['commercial_use'] == 'unknown'
                                        for x in unknown))

    def test_a_1_3_reader_reads_a_1_4_result(self):
        old = json.loads((Path(__file__).resolve().parent / 'schemas-1.3' / 'common.schema.json')
                         .read_text(encoding='utf-8'))
        self.assertNotIn('enum', old['$defs']['licence']['properties']['id'])        # it really is 1.3's
        self.assertNotIn('commercial_use', old['$defs']['licence']['properties'])
        for name in ('short/result-final.json', 'short/result-final-unheard.json', 'retext/result.json',
                     'revise/result.json', 'retext/result-still.json'):
            r = read(contract.EXAMPLES / name)
            self.assertEqual(contract.problems(r, 'result'), [], name)
            self.assertEqual([e.message for e in self.validator_1_3('result.schema.json').iter_errors(r)], [], name)

    def test_the_fake_sends_listed_licences(self):
        import letitedit.studio.licences as licences
        self.assertEqual(list(licences.IDS), self.IDS)
        self.assertEqual(self.errors(licences.block('generated'), self.LICENCE), [])


class Contract15(Base):
    """What contract 1.5 added: a third rule kind, prefer, below must and never; capabilities.rule_kinds; a 1.4
    install refuses a prefer and a 1.4 reader reads every 1.5 result."""

    RULE = 'common.schema.json#/$defs/rule'
    RESULT = 'common.schema.json#/$defs/rule_result'

    @staticmethod
    def validator_1_4(ref):
        """A validator of the frozen 1.4 schemas (tests/schemas-1.4): what a 1.4 install and reader check."""
        from jsonschema import Draft202012Validator
        from referencing import Registry, Resource
        reg = Registry()
        for f in sorted((Path(__file__).resolve().parent / 'schemas-1.4').rglob('*.schema.json')):
            doc = json.loads(f.read_text(encoding='utf-8-sig'))
            reg = reg.with_resource(doc['$id'], Resource.from_contents(doc))
        return Draft202012Validator({'$ref': contract.BASE + ref}, registry=reg)

    @staticmethod
    def errors(doc, ref):
        return [e.message for e in contract._validator(contract.BASE + ref).iter_errors(doc)]

    def prefer_job(self, job_id, kinds=('must', 'prefer')):
        rules = [{'id': f'r{i}', 'kind': k, 'text': f'a {k} rule'} for i, k in enumerate(kinds)]
        folder = self.folder(job_id)
        data = copy.deepcopy(read(contract.EXAMPLES / 'short' / 'job-preview.json'))
        data.update(job_id=job_id, contract_version='1.5')
        data.pop('output_dir', None)
        data['inputs'].update(rules=rules, sources={'none': True}, look_id='auto')
        for k in ('overlay_text', 'brand_kit', 'references'):
            data['inputs'].pop(k, None)
        (folder / 'job.json').write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        return folder

    def test_the_rule_kinds_are_must_never_and_prefer(self):
        doc = read(contract.SCHEMAS / 'common.schema.json')
        self.assertEqual(doc['$defs']['rule']['properties']['kind']['enum'], ['must', 'never', 'prefer'])
        for kind in ('must', 'never', 'prefer'):
            self.assertEqual(self.errors({'id': 'a', 'kind': kind, 'text': 'x'}, self.RULE), [], kind)
        for kind in ('should', 'Prefer', 'may', ''):
            self.assertNotEqual(self.errors({'id': 'a', 'kind': kind, 'text': 'x'}, self.RULE), [], kind)
        gave = {'id': 'p', 'status': 'not_applicable', 'how': 'ai_review', 'reason': 'Gave way to m.',
                'gave_way_to': ['m']}
        self.assertEqual(self.errors(gave, self.RESULT), [])
        self.assertNotEqual(self.errors({**gave, 'gave_way_to': []}, self.RESULT), [])
        self.assertNotEqual(self.errors({**gave, 'gave_way_to': 'm'}, self.RESULT), [])

    def test_capabilities_lists_the_rule_kinds(self):
        code, caps, err = cli('capabilities')
        self.assertEqual(code, 0, err)
        self.assertEqual(contract.problems(caps, 'kinds/capabilities'), [])
        enum = read(contract.SCHEMAS / 'common.schema.json')['$defs']['rule']['properties']['kind']['enum']
        self.assertEqual(caps['rule_kinds'], ['must', 'never', 'prefer'])
        self.assertEqual(caps['rule_kinds'], enum)

    def test_a_job_with_a_prefer_is_valid_here_and_refused_by_a_1_4_install(self):
        folder = self.prefer_job('p15-valid', ('must', 'never', 'prefer', 'prefer'))
        code, report, _ = cli('validate', folder)
        self.assertEqual((code, report['problems']), (0, []), report)
        old = list(self.validator_1_4('job.schema.json').iter_errors(read(folder / 'job.json')))
        self.assertTrue(old, 'a 1.4 install would take a prefer')
        bad = self.prefer_job('p15-should', ('must', 'should'))
        code, report, _ = cli('validate', bad)
        self.assertNotEqual(code, 0)
        self.assertEqual({p['code'] for p in report['problems']}, {'invalid_job'}, report)
        self.assertTrue(any(p['field'].startswith('inputs') for p in report['problems']), report)

    def test_a_1_4_reader_reads_a_1_5_result(self):
        old = json.loads((Path(__file__).resolve().parent / 'schemas-1.4' / 'common.schema.json')
                         .read_text(encoding='utf-8'))
        self.assertEqual(old['$defs']['rule']['properties']['kind']['enum'], ['must', 'never'])   # really 1.4's
        self.assertNotIn('gave_way_to', old['$defs']['rule_result']['properties'])
        for name in ('short/result-final.json', 'short/result-preview.json', 'short/result-final-unheard.json',
                     'retext/result.json', 'revise/result.json', 'capabilities/result.json'):
            r = read(contract.EXAMPLES / name)
            self.assertEqual(contract.problems(r, 'result'), [], name)
            self.assertEqual([e.message for e in self.validator_1_4('result.schema.json').iter_errors(r)], [], name)

    def test_the_short_example_has_a_missed_prefer_and_one_that_gave_way_beside_a_ready_verdict(self):
        job = read(contract.EXAMPLES / 'short' / 'job-preview.json')
        kinds = {r['id']: r['kind'] for r in job['inputs']['rules']}
        self.assertIn('prefer', kinds.values())
        final = read(contract.EXAMPLES / 'short' / 'result-final.json')
        self.assertEqual([r['id'] for r in final['rules']], list(kinds))
        prefers = [r for r in final['rules'] if kinds[r['id']] == 'prefer']
        missed = [r for r in prefers if r['status'] == 'not_met']
        gave = [r for r in prefers if r.get('gave_way_to')]
        self.assertTrue(missed and gave)
        self.assertEqual(final['review']['verdict'], 'ready')
        for r in gave:
            self.assertEqual(r['status'], 'not_applicable')
            self.assertTrue(set(r['gave_way_to']) <= set(kinds) - {r['id']})
            self.assertTrue(all(x in r['reason'] for x in r['gave_way_to']))
        for f in sorted(contract.EXAMPLES.rglob('result*.json')):     # gave_way_to: a not_applicable prefer only
            for r in read(f).get('rules') or []:
                if 'gave_way_to' in r:
                    self.assertEqual(r['status'], 'not_applicable', f)

    def test_the_fake_reports_a_missed_prefer_and_the_verdict_stays(self):
        if CONFIG['target'] != 'fake':
            self.skipTest("the real Short's prefer is checked by the Studio's unit tests (test_studio_prefer)")
        preview = self.prefer_job('p15-preview', ('must', 'prefer'))
        code, out, err = cli('run', preview, timeout=300)
        self.assertEqual(code, 0, err or out)
        r = self.check_result(preview, 'done')
        self.assertEqual([x['status'] for x in r['rules']], ['could_not_check', 'could_not_check'])
        final = self.folder('p15-final')
        (final / 'job.json').write_text(json.dumps({
            'contract_version': '1.5', 'job_id': 'p15-final', 'kind': 'short', 'priority': 'normal',
            'from_job': 'p15-preview', 'inputs': {'tier': 'final'}}), encoding='utf-8')
        code, out, err = cli('run', final, timeout=300)
        self.assertEqual(code, 0, err or out)
        r = self.check_result(final, 'done')
        by = {x['id']: x for x in r['rules']}
        self.assertEqual((by['r0']['status'], by['r1']['status']), ('could_not_check', 'not_met'))
        example = read(contract.EXAMPLES / 'short' / 'result-final.json')
        self.assertEqual(r['review']['verdict'], example['review']['verdict'])


def frozen_validator(version, ref):
    """Validate with the exact definitions shipped to a reader of this minor."""
    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource
    reg = Registry()
    for f in sorted((CONTRACT / 'tests' / f'schemas-{version}').rglob('*.schema.json')):
        doc = read(f)
        reg = reg.with_resource(doc['$id'], Resource.from_contents(doc))
    return Draft202012Validator({'$ref': contract.BASE + ref}, registry=reg)


class Contract16(Base):
    """What contract 1.6 added: the font licence ids OFL-1.1, Apache-2.0 and Ubuntu-font-1.0, sent only to a job whose
    contract_version is 1.6 or later; a 1.5 job gets unknown with the licence named in note and validates against the
    frozen 1.5 schemas."""

    LICENCE = 'common.schema.json#/$defs/licence'
    FONT_IDS = ['OFL-1.1', 'Apache-2.0', 'Ubuntu-font-1.0']

    @staticmethod
    def validator_1_5(ref):
        """A validator of the frozen 1.5 schemas (tests/schemas-1.5): what a 1.5 install and reader check."""
        return frozen_validator('1.5', ref)

    @staticmethod
    def errors(doc, ref):
        return [e.message for e in contract._validator(contract.BASE + ref).iter_errors(doc)]

    def errors_1_5(self, doc, ref):
        return [e.message for e in self.validator_1_5(ref).iter_errors(doc)]

    @staticmethod
    def font_licences(r):
        return [a['licence'] for a in (r.get('provenance') or {}).get('assets') or [] if a.get('kind') == 'font']

    def test_the_font_ids_are_in_1_6_and_not_in_1_5(self):
        enum = read(contract.SCHEMAS / 'common.schema.json')['$defs']['licence']['properties']['id']['enum']
        old = read(Path(__file__).resolve().parent / 'schemas-1.5' / 'common.schema.json')
        old_enum = old['$defs']['licence']['properties']['id']['enum']
        self.assertIn('prefer', old['$defs']['rule']['properties']['kind']['enum'])          # really 1.5's
        self.assertEqual([x for x in enum if x not in old_enum], self.FONT_IDS)
        self.assertTrue(set(old_enum) <= set(enum))
        sys.path.insert(0, str(BRIDGE))
        import letitedit.studio.licences as licences
        for lid in self.FONT_IDS:
            lic = licences.block(lid)
            self.assertEqual((lic['commercial_use'], lic['attribution_required']), ('allowed', False), lid)
            self.assertEqual(self.errors(lic, self.LICENCE), [], lid)
            self.assertNotEqual(self.errors_1_5(lic, self.LICENCE), [], lid)
            old_lic = licences.for_version(lic, '1.5')
            self.assertEqual(old_lic['id'], 'unknown')
            self.assertNotIn('attribution_required', old_lic)
            self.assertIn(lid, old_lic['note'])
            self.assertEqual(self.errors_1_5(old_lic, self.LICENCE), [], lid)
            self.assertIs(licences.for_version(lic, '1.6'), lic)
            self.assertIs(licences.for_version(lic, '1.7'), lic)

    def test_the_still_example_is_1_6_with_an_ofl_font_and_the_1_2_retext_has_it_unknown(self):
        job = read(contract.EXAMPLES / 'still' / 'job.json')
        r = read(contract.EXAMPLES / 'still' / 'result.json')
        self.assertEqual((job['contract_version'], r['contract_version']), ('1.6', '1.6'))
        self.assertEqual([x['id'] for x in self.font_licences(r)], ['OFL-1.1'])
        self.assertEqual(contract.problems(r, 'result'), [])
        self.assertNotEqual([e.message for e in self.validator_1_5('result.schema.json').iter_errors(r)], [])
        rs = read(contract.EXAMPLES / 'retext' / 'result-still.json')
        self.assertEqual(read(contract.EXAMPLES / 'retext' / 'job-still.json')['contract_version'], '1.2')
        fonts = self.font_licences(rs)
        self.assertEqual([x['id'] for x in fonts], ['unknown'])
        self.assertIn('OFL-1.1', fonts[0]['note'])
        self.assertEqual([e.message for e in self.validator_1_5('result.schema.json').iter_errors(rs)], [])

    def test_the_fake_still_gives_ofl_at_1_6_and_unknown_at_1_5(self):
        if CONFIG['target'] != 'fake':
            self.skipTest("the real still's font licence is checked by test_studio_still and a real still job")
        got = {}
        for v in ('1.6', '1.5'):
            folder = self._from_example('still/job.json', f'f16-still-{v[-1]}', contract_version=v)
            code, out, err = cli('run', folder, timeout=300)
            self.assertEqual(code, 0, err or out)
            got[v] = self.check_result(folder, 'done')
        self.assertEqual([x['id'] for x in self.font_licences(got['1.6'])], ['OFL-1.1'])
        old = self.font_licences(got['1.5'])
        self.assertEqual([x['id'] for x in old], ['unknown'])
        self.assertIn('SIL Open Font License 1.1', old[0]['note'])
        self.assertEqual([e.message for e in self.validator_1_5('result.schema.json').iter_errors(got['1.5'])], [])
        retext = self._from_example('retext/job-still.json', 'f16-retext-5', contract_version='1.5',
                                    from_job='f16-still-6')
        code, out, err = cli('run', retext, timeout=300)
        self.assertEqual(code, 0, err or out)
        r = self.check_result(retext, 'done')
        self.assertEqual([x['id'] for x in self.font_licences(r)], ['unknown'], 'a 1.5 retext of a 1.6 still')
        self.assertEqual([e.message for e in self.validator_1_5('result.schema.json').iter_errors(r)], [])


class Contract17(Base):
    def test_schema_file_manifest_and_hashes(self):
        import hashlib
        manifest = read(CONTRACT / 'tests' / 'schema-sha256.json')
        for version, root in (('1.6', CONTRACT / 'tests' / 'schemas-1.6'), ('1.7', CONTRACT / 'tests' / 'schemas-1.7'),
                              ('1.8', CONTRACT / 'schemas')):
            hashes = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes().replace(b'\r\n', b'\n')).hexdigest()
                      for p in sorted(root.rglob('*.schema.json'))}
            self.assertEqual(hashes, manifest[version])
        changed = {k for k, v in manifest['1.7'].items() if manifest['1.6'][k] != v}
        self.assertEqual(changed, {'common.schema.json', 'kinds/capabilities.schema.json'})

    def test_only_a_versioned_request_can_receive_the_third_engine(self):
        old_caps = frozen_validator('1.6', 'kinds/capabilities.schema.json#/$defs/output')
        code, out, err = cli('capabilities')
        self.assertEqual(code, 0, err or out)
        old_caps.validate(out)
        for version in ('1.6', '1.7'):
            folder = self.job(f'caps-{version}', contract_version=version)
            code, r, err = cli('run', folder)
            self.assertEqual(code, 0, err or r)
            if version == '1.6':
                frozen_validator('1.6', 'result.schema.json').validate(r)
                self.assertNotIn('antigravity', r['output']['ai']['available'])
            elif CONFIG['target'] == 'fake':
                self.assertIn('antigravity', r['output']['ai']['available'])
                self.assertFalse(old_caps.is_valid(r['output']))


class Contract18(Base):
    def test_older_examples_still_match_the_frozen_1_7_schemas(self):
        for path in contract.EXAMPLES.rglob('*.json'):
            doc = read(path)
            if contract.sketch_reader(doc.get('contract_version')):
                continue
            name = path.name.split('.')[0].split('-')[0]
            with self.subTest(example=path.name):
                frozen_validator('1.7', name + '.schema.json').validate(doc)

    def test_sketch_is_opt_in_for_cli_and_job(self):
        for version in (None, '1.6', '1.7', '1.8', '1.10'):
            args = ['--contract-version', version] if version else []
            code, caps, err = cli('capabilities', *args)
            self.assertEqual(code, 0, err)
            replies = [caps]
            if version:
                folder = self.job('caps18-' + version, contract_version=version)
                code, result, err = cli('run', folder)
                self.assertEqual(code, 0, err or result)
                replies.append(result['output'])
            for out in replies:
                if version in ('1.8', '1.10'):
                    sketch = out['kinds']['sketch']
                    self.assertFalse(sketch['uses_ai'])
                    self.assertTrue(sketch['heavy'])
                    self.assertEqual(sketch['sizes'], ['story_9x16', 'feed_4x5'])
                    self.assertEqual(sketch['limits']['max_entries'], 200)
                    self.assertEqual(out['still_sizes'], [{'id': 'story_9x16', 'width': 1080, 'height': 1920},
                                                          {'id': 'feed_4x5', 'width': 1080, 'height': 1350}])
                    self.assertTrue(out['stills_layouts'])
                    self.assertTrue(all(one['sizes'] == ['story_9x16', 'feed_4x5'] for one in out['stills_layouts']))
                else:
                    self.assertEqual(out['contract_version'], '1.7')
                    self.assertNotIn('sketch', out['kinds'])
                    if CONFIG['target'] == 'real':      # the fake's older answers list the example's proposed sizes
                        self.assertEqual([size['id'] for size in out['still_sizes']], ['story_9x16'])
                        self.assertFalse(any('sizes' in one for one in out['stills_layouts']))
                    frozen_validator('1.7', 'kinds/capabilities.schema.json#/$defs/output').validate(out)
                    if version:
                        self.assertEqual(result['contract_version'], '1.7')
                        self.assertEqual(result['versions']['contract'], '1.7')

    def test_old_sketch_is_refused_and_fake_runs_both_types(self):
        spec = read(contract.EXAMPLES / 'sketch' / 'job.json')
        folder = self.job('old-sketch', 'sketch', spec['inputs'], contract_version='1.7')
        self.assertIn('kind_not_installed', [p['code'] for p in cli('validate', folder)[1]['problems']])
        if CONFIG['target'] == 'fake':
            folder = self.job('fake-sketch', 'sketch', spec['inputs'], contract_version='1.8')
            self.assertEqual(cli('run', folder)[0], 0)
            result = self.check_result(folder, 'done')
            rows = result['output']['entries']
            self.assertEqual([e['id'] for e in rows], [e['id'] for e in spec['inputs']['entries']])
            self.assertEqual([e['status'] for e in rows], ['made', 'made'])
            self.assertEqual(len(result['outputs']), 3)
            self.assertNotIn('ai', result['cost'])


    def sketch_job(self, name):
        media = self.tmp / 'sketch media'
        media.mkdir(exist_ok=True)
        picture = media / 'a.jpg'
        if not picture.exists():
            plain_picture(picture, (360, 640))
        inputs = {'entries': [{'id': 'a', 'type': 'picture', 'size': 'story_9x16', 'source': {'path': str(picture)}}]}
        return {'contract_version': '1.8', 'job_id': name, 'kind': 'sketch', 'inputs': inputs,
                'output_dir': str(self.tmp / 'sketch jobs' / name)}

    @contextlib.contextmanager
    def quiet_studio(self):
        """A Studio folder of this test's own, where nothing has ever run."""
        before = dict(CONFIG)
        home = Path(tempfile.mkdtemp(prefix='studio-contract-quiet-'))
        CONFIG.update(home=home, env={**CONFIG['env'], 'LETITEDIT_STUDIO_HOME': str(home), 'LETITEDIT_JOBS_IDLE': '2'})
        if CONFIG['target'] == 'fake':
            CONFIG['cli'] = [*CONFIG['cli'][:-1], str(home)]
        try:
            self.assertEqual(list(home.rglob('worker.json')), [])
            yield home
        finally:
            CONFIG.update(before)
            time.sleep(4)
            shutil.rmtree(home, ignore_errors=True)

    def test_a_sketch_starts_from_submit_alone(self):
        with self.quiet_studio():
            spec = self.sketch_job('alone')
            folder = Path(spec['output_dir'])
            folder.mkdir(parents=True)
            (folder / 'job.json').write_text(json.dumps(spec), encoding='utf-8')
            self.assertEqual(cli('submit', folder)[0], 0)
            wait_until((folder / 'result.json').exists, 60)          # no other call is made
            self.assertEqual(self.check_result(folder, 'done')['output']['entries'][0]['status'], 'made')

    def test_a_dropped_sketch_starts_at_the_next_call_or_by_a_running_watch(self):
        with self.quiet_studio() as home:
            self.assertEqual(cli('capabilities')[0], 0)
            spec = self.sketch_job('dropped')
            (home / 'inbox' / 'dropped.json').write_text(json.dumps(spec), encoding='utf-8')
            time.sleep(3)
            folder = Path(spec['output_dir'])
            self.assertFalse((folder / 'job.json').exists())         # nothing reads an inbox by itself
            self.assertEqual(cli('status', 'dropped')[0], 0)
            wait_until((folder / 'result.json').exists, 60)
            self.assertEqual(self.check_result(folder, 'done')['output']['entries'][0]['status'], 'made')
            spec = self.sketch_job('watched')
            watch = subprocess.Popen(CONFIG['cli'] + ['watch', '--idle-s', '5'], stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, env={**os.environ, **CONFIG['env']},
                                     creationflags=NO_WINDOW if os.name == 'nt' else 0)
            try:
                time.sleep(1)
                (home / 'inbox' / 'watched.json').write_text(json.dumps(spec), encoding='utf-8')
                folder = Path(spec['output_dir'])
                wait_until((folder / 'result.json').exists, 60)
                self.check_result(folder, 'done')
                watch.wait(timeout=60)
            finally:
                if watch.poll() is None:
                    watch.kill()
                    watch.wait()


    def still(self, name, layout, text, pictures, version='1.8', **inputs):
        folder = self.folder('still media')
        photo = folder / 'p.jpg'
        if not photo.exists():
            plain_picture(photo, (90, 160))
        return self.job(name, 'still', {'layout': layout, 'text': text, 'pictures': [{'path': str(photo)}] * pictures,
                                        'sizes': ['story_9x16'], **inputs}, contract_version=version)

    def test_validate_answers_the_eight_bad_stills(self):
        bad = read(CONTRACT / 'tests' / 'bad-stills.json')
        self.assertEqual(len(bad), 8)
        for n, one in enumerate(bad):
            for version in ('1.0', '1.7', '1.8'):
                with self.subTest(one['about'], version=version):
                    code, out, err = cli('validate', self.still(f'bad-still-{n}-{version}', one['layout'], one['text'],
                                                                one['pictures'], version))
                    self.assertEqual((code, out['valid']), (2, False), err)
                    self.assertEqual([(p['field'], p['code']) for p in out['problems']], [(one['field'], one['code'])])
        out = cli('validate', self.still('two-bad', 'fact_card', {'lines': []}, 2))[1]      # each cause, at once
        self.assertEqual(sorted((p['field'], p['code']) for p in out['problems']), [
            ('inputs.pictures', 'still_pictures'), ('inputs.text.lines', 'still_text'), ('inputs.text.title', 'still_text')])
        folder = self.still('bad-still-sent', 'photo', {'title': 'x' * 49}, 1)
        self.assertEqual(cli('submit', folder)[0], 2)
        self.assertEqual(read(folder / 'result.json')['error']['code'], 'still_text')
        good = [('photo', {}, 1), ('photo_dump', {'title': 'x' * 48}, 10), ('before_after', {}, 2), ('quote', {'quote': 'x'}, 0),
                ('this_or_that', {'question': 'a', 'left': 'b', 'right': 'c'}, 2), ('fact_card', {'title': 'a', 'lines': ['x' * 100]}, 1)]
        for n, (layout, text, pictures) in enumerate(good):
            with self.subTest('good', layout=layout):
                out = cli('validate', self.still(f'good-still-{n}', layout, text, pictures))[1]
                self.assertEqual((out['valid'], out['problems']), (True, []))

    def test_a_size_no_still_is_made_in(self):
        old = ('1.6', '1.7') if CONFIG['target'] == 'real' else ()     # the fake makes its example's sizes for them
        for version in (*old, '1.8'):
            for sizes, bad in ((['story_9x16', 'feed_1x1'], 1), (['feed_4x5', 'story_9x16'], version != '1.8'),
                               (['story_9x16'], 0)):
                with self.subTest(version=version, sizes=sizes):
                    out = cli('validate', self.still(f'size-{version}-{"-".join(sizes)}', 'photo', {}, 1, version, sizes=sizes))[1]
                    self.assertEqual([(p['field'], p['code']) for p in out['problems']],
                                     [('inputs.sizes', 'still_size')] * bad)

    def test_validate_answers_channels_stills(self):
        fixtures = CONTRACT / 'tests' / 'channel-stills.json'
        if not fixtures.is_file():
            self.skipTest("a caller's own still jobs are internal fixtures, not in the public source release")
        for n, one in enumerate(read(fixtures)):
            for version, want in one['problems'].items():
                if CONFIG['target'] == 'fake' and version != '1.8' and one['job']['inputs']['sizes'] != ['story_9x16']:
                    continue                             # the fake makes its example's sizes for an older job
                with self.subTest(one['about'], version=version):
                    spec = {**one['job'], 'contract_version': version, 'job_id': f'channel-still-{n}-{version}'}
                    spec['output_dir'] = str(self.tmp / 'channel stills' / spec['job_id'])
                    folder = Path(spec['output_dir'])
                    folder.mkdir(parents=True)
                    (folder / 'job.json').write_text(json.dumps(spec), encoding='utf-8')
                    out = cli('validate', folder)[1]
                    said = [[p['field'], p['code']] for p in out['problems'] if p['code'] != 'ai_unavailable']
                    self.assertEqual(said, want, out)
                    if CONFIG['target'] == 'fake' and not want:
                        self.assertEqual(cli('run', folder)[0], 0)
                        result = self.check_result(folder, 'done')
                        self.assertEqual([s['size'] for s in result['output']['sets']], spec['inputs']['sizes'])
                        again = self.job(f'channel-revise-{n}', 'revise', {'notes': [{'text': 'Calmer'}]},
                                         contract_version='1.6', from_job=spec['job_id'])
                        self.assertEqual(cli('run', again)[0], 0)
                        self.assertEqual([s['size'] for s in self.check_result(again, 'done')['output']['sets']],
                                         spec['inputs']['sizes'])


class RealShort(Base):
    """A Short preview, then a final from it, on letitedit's own test footage, through New video (the real letitedit
    only). It uses the person's AI and takes about an hour, so it runs only when STUDIO_CONTRACT_AI=1."""

    def setUp(self):
        super().setUp()
        if CONFIG['target'] == 'fake':
            self.skipTest("the fake's Short is tested on its examples (Kinds, Contract11)")
        if os.environ.get('STUDIO_CONTRACT_AI') != '1':
            self.skipTest("uses the person's AI for about an hour: set STUDIO_CONTRACT_AI=1 to run it")

    def wait_long(self, folder, hours=3):
        end = time.monotonic() + hours * 3600
        while time.monotonic() < end:
            st = read(Path(folder) / 'status.json') or {}
            if st.get('state') in FINAL:
                return st
            time.sleep(20)
        self.fail(f'{folder} did not finish in {hours} h')

    def test_a_preview_then_a_final_on_test_footage(self):
        quick = Path(os.environ.get('LETITEDIT_ROOT') or BRIDGE.parent) / 'test-footage' / 'quick'
        footage = self.folder('rs-footage')
        for name in ('talk-60s.mp4', 'broll-5s.mp4'):
            if not (quick / name).is_file():
                self.skipTest("needs letitedit's own test footage (test-footage/quick)")
            shutil.copy2(quick / name, footage / name)
        before = sorted((p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in footage.iterdir())
        inputs = {'tier': 'preview',
                  'idea': {'idea_id': 'rs-fan', 'title': 'A new vent fan', 'target_seconds': 25,
                           'about': 'The new 12 dollar vent fan and how it compares with the old one.'},
                  'sources': {'pieces': [{'path': str(footage / 'talk-60s.mp4'), 'in': 0, 'out': 50},
                                         {'path': str(footage / 'broll-5s.mp4')}], 'strict': True},
                  'look_id': 'auto', 'rules': [{'id': 'no-house-numbers', 'kind': 'never',
                                                'text': 'Never show a house number'}],
                  'platforms': [{'id': 'youtube_shorts'}, {'id': 'tiktok', 'max_mb': 20}, {'id': 'youtube'}],
                  'deliver': {'srt': True, 'cover': True, 'project': True, 'post_text': True},
                  'overlay_text': [{'text': '@contract', 'placement': 'top'},
                                   {'text': 'Made with AI images', 'placement': 'bottom',
                                    'if': ['ai_generated_media']}]}
        preview = self.job('rs-preview', kind='short', inputs=inputs)
        self.assertEqual(cli('submit', preview)[0], 0)
        self.assertEqual(self.wait_long(preview)['state'], 'done', read(preview / 'result.json'))
        r = self.check_result(preview, 'done')
        self.assertEqual(r['output']['files'], [])
        self.assertTrue((preview / r['proxy']['video']).is_file())
        self.assertTrue((preview / r['proxy']['poster']).is_file())
        self.assertLessEqual((preview / r['proxy']['video']).stat().st_size, 8_000_000)
        self.assertEqual(r['review']['verdict'], 'not_reviewed')
        self.assertIn('no-house-numbers', {x['id'] for x in r['rules']})
        self.assertEqual({t['overlay']['from'] for t in r['text_items'] if 'overlay' in t},
                         {'inputs.overlay_text.0', 'inputs.overlay_text.1'})
        self.assertTrue(r['cost']['measured'])
        final = self.job('rs-final', kind='short', inputs={'tier': 'final'}, from_job='rs-preview')
        self.assertEqual(cli('submit', final)[0], 0)
        self.assertEqual(self.wait_long(final)['state'], 'done', read(final / 'result.json'))
        r = self.check_result(final, 'done')
        files = {f['platform']: f for f in r['output']['files']}
        self.assertEqual(files['youtube']['status'], 'refused')
        self.assertEqual(files['youtube']['reason'], 'shape_differs')
        for pid, cap in (('youtube_shorts', None), ('tiktok', 20_000_000)):
            self.assertEqual(files[pid]['status'], 'made', files[pid])
            video = final / files[pid]['video']
            if cap:
                self.assertLessEqual(video.stat().st_size, cap)
            self.assertTrue((final / files[pid]['srt']).is_file())
        for o in r['outputs']:
            if o['role'] in ('video', 'proxy', 'cover', 'poster'):
                self.assertEqual(o.get('location_metadata'), 'none', o)
        self.assertIn(r['review']['verdict'], ('ready', 'revise', 'incomplete', 'blocked'))
        self.assertTrue(r['text_items'])
        self.assertEqual(sorted((p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in footage.iterdir()),
                         before, 'the footage folder was written to')


def split_cli(command):
    if not command.strip():
        raise ValueError('expected a command')
    if os.name != 'nt':
        return shlex.split(command)
    import ctypes
    count = ctypes.c_int()
    split = ctypes.WinDLL('shell32', use_last_error=True).CommandLineToArgvW
    split.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_int)]
    split.restype = ctypes.POINTER(ctypes.c_wchar_p)
    args = split(command.lstrip(), ctypes.byref(count))
    if not args:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return args[:count.value]
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(args, ctypes.c_void_p))


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--target', choices=('fake', 'real'), default='fake')
    ap.add_argument('--cli', type=split_cli, help='the command line to test, quoted as one string')
    a, rest = ap.parse_known_args(argv)
    configure(a.target, a.cli)
    try:
        run = unittest.main(module=__name__, argv=[sys.argv[0]] + rest, exit=False, verbosity=2)
    finally:
        shutil.rmtree(CONFIG['home'], ignore_errors=True)
    return 0 if run.result.wasSuccessful() else 1


if __name__ == '__main__':
    sys.exit(main())
