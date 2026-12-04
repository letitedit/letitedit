"""Stop the build when the model list made from this PC's records is not the committed models-manifest.json.

    python -I check_manifest.py --root <source folder> --made <the list make_manifest.py just wrote>

Most records (models\\*\\SOURCE.md) are not in git, so a note made on the build PC could change what customers download.
The made list must equal git's copy (HEAD) in everything but `generated`; the file the installer ships must be git's copy
too. Nothing is written. Exit code 1 and the entries that differ otherwise.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

LIST = 'release/installer/models-manifest.json'


def differences(committed, made):
    """The top-level keys (but `generated`) and model ids whose values differ."""
    keys = sorted(k for k in (committed.keys() | made.keys()) - {'generated', 'models'}
                  if k not in committed or k not in made or committed[k] != made[k])
    a, b = ({e['id']: e for e in m.get('models', [])} for m in (committed, made))
    models = sorted(i for i in a.keys() | b.keys() if a.get(i) != b.get(i))
    if not models and committed.get('models') != made.get('models'):
        keys.append('models (their order or duplicate entries)')
    return keys, models, a, b


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--made', required=True)
    o = ap.parse_args(argv)
    shown = subprocess.run(['git', '-C', o.root, 'show', 'HEAD:' + LIST], capture_output=True,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if shown.returncode:
        print(f'CHECK: git has no {LIST} to compare with: {shown.stderr.decode("utf-8", "replace").strip()}')
        return 1
    committed = json.loads(shown.stdout)
    made = json.loads(Path(o.made).read_text(encoding='utf-8'))
    ships = json.loads((Path(o.root) / LIST).read_text(encoding='utf-8'))
    bad = 0
    dirty = [subprocess.run(['git', '-C', o.root, 'diff', *extra, '--quiet', '--', LIST],
                           capture_output=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).returncode
             for extra in ([], ['--cached'])]
    if ships != committed or any(dirty):
        print(f'CHECK: {LIST} has changes that are not committed')
        bad = 1
    keys, models, a, b = differences(committed, made)
    for k in keys:
        print(f'CHECK: {k} differs from the committed list')
    for i in models:
        said = [f"{len(x[i]['files'])} files, {x[i].get('size_text')}" if i in x else 'absent' for x in (a, b)]
        print(f'CHECK: {i}: committed {said[0]}; made from this PC\'s records {said[1]}')
    if keys or models:
        print('       undo the local record, or, if the change is meant to ship, run make_manifest.py, read the difference and commit it')
        bad = 1
    if not bad:
        print(f'   the same {len(b)} models as the committed list')
    return bad


if __name__ == '__main__':
    sys.exit(main())
