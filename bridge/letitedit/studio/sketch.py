"""Studio sketch stage. Isolate every source access, including still decoders, under one deadline."""
from __future__ import annotations

from contextlib import nullcontext
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from letitedit.core import render_lock
from letitedit.studio import contract_schemas as contract
from letitedit.studio import files, sketch_batch


def run_worker(scratch, timeout, check):
    deadline = time.monotonic() + timeout
    cmd = [sys.executable, str(Path(__file__).with_name('sketch_worker.py')), str(scratch)]
    with render_lock.popen_tied(cmd, creationflags=render_lock.background_flags() |
                                getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
        try:
            while proc.poll() is None:
                check()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError('This sketch entry exceeded its time limit.')
                try:
                    proc.wait(timeout=min(remaining, 0.1))
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    return files.read_json(scratch / 'reply.json') if proc.returncode == 0 else None


def make_entry(folder, home, index, entry, check):
    field = f'inputs.entries.{index}'
    kind = entry['type']
    work = folder / 'work'
    work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work, prefix='sketch-', ignore_cleanup_errors=True) as temp:
        scratch = Path(temp)
        files.write_json(scratch / 'request.json', {'entry': entry, 'home': str(home)})
        timeout = contract.sketch_options()['limits'][kind + '_timeout_s']
        # PC queue time is separate from the source/encode deadline.
        turn = render_lock.slot(f'Studio sketch clip {index + 1}', caller_pids=render_lock.ancestors(),
                                cancelled=lambda: check() or False) if kind == 'clip' else nullcontext()
        with turn:
            try:
                row = run_worker(scratch, timeout, check)
            except TimeoutError:
                return dict(id=entry['id'], status='refused', reason='source_slow', field=field,
                            message=f'The entry took longer than {timeout} seconds.'), []
        if not row:
            return dict(id=entry['id'], status='refused', reason='render_failed', field=field,
                        message='The sketch worker stopped before finishing.'), []
        if row['status'] == 'refused':
            row['field'] = field + '.' + row['field']
            return row, []
        check()
        (folder / 'files').mkdir(exist_ok=True)
        outputs = []
        for role in ('image', 'video', 'poster'):
            if role in row:
                path = scratch / row[role]
                rel = f'files/{index + 1:03d}{path.suffix}'
                os.replace(path, folder / rel)
                row[role] = rel
                outputs.append(files.output_entry(folder, rel, role, location_metadata='none'))
        return row, outputs


def entries(ctx, job_dir, job, attempt, check):
    for left in (Path(job_dir) / 'work').glob('sketch-*'):       # an entry a crash cut short; its copy was never delivered
        shutil.rmtree(left, ignore_errors=True)

    def make(index, entry):
        return make_entry(Path(job_dir), ctx.inputs['home'], index, entry, check)

    outputs, output, _ = sketch_batch.run(job, job_dir, make, check)
    return {'__result__': True, 'outputs': outputs, 'output': output}
