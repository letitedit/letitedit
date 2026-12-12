"""Lays out the Mac app's payload, letitedit.app/Contents/Resources/payload (tests/t486/PLAN.md 2.1 and 2.3;
release/macos/package/SETUP.md says what setup.sh needs from it), then seals the app again.

    python3 -I stage_payload.py --app <letitedit.app> --uv <uv> --node <node folder> --editor <editor checkout>
                                --build YYYYMMDD.N [--version 1.0.0-beta-YYYYMMDD.N] [--check]

The same files as the Linux package (release/linux/package/stage_payload.py, which reads release/installer/letitedit.iss
the way the Windows installer's file_list.py does), with the Mac pieces in place of the Linux ones:
- no app/ folder: the editor and engine are the app itself (setup.sh links <root>/app/letitedit.app to it);
- setup/setup.sh and setup/install_env.sh, uninstall.sh and "Uninstall letitedit.command" (release/macos/package/);
- setup/uv/uv for Apple chips and motion/node/bin/node (Node for darwin-arm64), both as their makers ship them;
- the tool server's package lists with onnxruntime in place of onnxruntime-directml (as Linux);
- setup/letitedit-install.json for macos-arm64;
- WRITTEN-OFFER.txt (release/source/WRITTEN-OFFER-mac.txt) and licences/macos-libraries-NOTICES.txt.
No install.sh, desktop entry or README-LINUX.txt; no __pycache__ or .DS_Store. --check lists the missing inputs and
stages nothing. Runs on the build Mac from the tools checkout (the data folders git leaves out must be in it, as for
the Linux package); nothing outside the app's payload folder is changed. The app is then sealed again with its ad-hoc
signature (T487 signs it for distribution).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]                       # the tools checkout
LINUX = ROOT / 'release' / 'linux' / 'package'
SKIP_NAMES = {'.DS_Store'}
SKIP_DIRS = {'__pycache__'}


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


linux = _load('letitedit_linux_stage_payload', LINUX / 'stage_payload.py')   # entries(), expand(), windows_only()
package_path = linux.package_path


def plan_files(editor):
    """[(source file, its path in the payload)], [missing sources], [left-out Windows sources]"""
    linux.EDITOR = Path(editor) if editor else None
    plan, missing, skipped = [], [], []
    for source, dest, name, excludes, recurse, optional in linux.entries():
        if linux.windows_only(source):
            skipped.append(source)
            continue
        files = linux.expand(source, excludes, recurse)
        if not files and not optional and not linux.file_list.staged_at_build(linux.resolve(source)):
            missing.append(source)
        for f, rel in files:
            top = Path(dest).parts[0] if dest else ''
            if f.suffix.lower() in linux.SKIP_SUFFIXES and top not in linux.SKIP_TREES:
                continue
            target = Path(dest) / (name if name else rel)
            if f.name in SKIP_NAMES or SKIP_DIRS.intersection(target.parts):
                continue
            if not package_path(target):
                raise SystemExit(f'The package must leave writable path {target} to the user.')
            plan.append((f, target))
    return plan, missing, skipped


def make_executable(p):
    p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--app', required=True, help='the staged letitedit.app (release/macos/stage.sh)')
    ap.add_argument('--uv', required=True, help='uv for aarch64-apple-darwin')
    ap.add_argument('--node', required=True, help='a Node.js darwin-arm64 release folder (bin/node, LICENSE)')
    ap.add_argument('--editor', required=True, help='the editor checkout, for the licences letitedit.iss takes from it')
    ap.add_argument('--build', required=True, help='the build number, YYYYMMDD.N')
    ap.add_argument('--version', default='')
    ap.add_argument('--mac-setup', default=str(HERE), help="the folder holding the Mac setup files (default: this one)")
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args(argv)
    if not re.fullmatch(r'\d{8}\.\d+', a.build):
        raise SystemExit('--build must be YYYYMMDD.N')
    version = a.version or f'1.0.0-beta-{a.build}'
    app, node, mac = Path(a.app), Path(a.node), Path(a.mac_setup)
    plan, missing, skipped = plan_files(a.editor)
    mac_files = {'setup/setup.sh': mac / 'setup.sh', 'setup/install_env.sh': mac / 'install_env.sh',
                 'uninstall.sh': mac / 'uninstall.sh', 'Uninstall letitedit.command': mac / 'Uninstall letitedit.command',
                 'setup/activate_version.py': LINUX / 'activate_version.py',
                 # the Mac's written offer and its libraries' notices (release/macos/mac_sources.py notices)
                 'WRITTEN-OFFER.txt': ROOT / 'release' / 'source' / 'WRITTEN-OFFER-mac.txt',
                 'licences/macos-libraries-NOTICES.txt': HERE.parent / 'macos-libraries-NOTICES.txt'}
    for need in [app / 'Contents' / 'MacOS' / 'letitedit', app / 'Contents' / 'MacOS' / 'melt', Path(a.uv),
                 node / 'bin' / 'node', node / 'LICENSE', *mac_files.values()]:
        if not need.exists():
            missing.append(str(need))
    if a.check or missing:
        print(json.dumps({'files': len(plan), 'missing': missing, 'left_out_windows_only': skipped}, indent=1))
        return 1 if missing else 0

    out = app / 'Contents' / 'Resources' / 'payload'
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    t0 = time.time()
    for f, target in plan:
        linux.copy(f, out / target)
    # Python tools: uv, the package lists (Linux's: onnxruntime for onnxruntime-directml), the setup scripts
    linux.copy(Path(a.uv), out / 'setup' / 'uv' / 'uv')
    for n in ('requirements-bridge.txt', 'requirements-bridge-nodeps.txt'):
        linux.linux_requirements(ROOT / 'release' / 'env' / n, out / 'setup' / 'env' / n)
    for target, src in mac_files.items():
        linux.copy(src, out / target)
    # motion clips' Node (its licence also ships as motion/node/LICENSE-node.txt from letitedit.iss)
    linux.copy(node / 'bin' / 'node', out / 'motion' / 'node' / 'bin' / 'node')
    linux.copy(node / 'LICENSE', out / 'motion' / 'node' / 'LICENSE.txt')
    for p in ('setup/uv/uv', 'motion/node/bin/node', 'setup/setup.sh', 'setup/install_env.sh', 'uninstall.sh',
              'Uninstall letitedit.command'):
        make_executable(out / p)
    node_version = (node / 'VERSION').read_text().strip() if (node / 'VERSION').is_file() else ''
    marker = {'product': 'letitedit', 'version': version, 'build': a.build, 'editor': f'letitedit-{a.build}.sh',
              'system': 'macos-arm64', 'built': time.strftime('%Y-%m-%dT%H:%M:%S'), 'python': '3.14.7',
              'node': node_version, 'requirements': 'setup/env/requirements-bridge*.txt'}
    (out / 'setup' / 'letitedit-install.json').write_text(json.dumps(marker, indent=1) + '\n', encoding='utf-8')
    (out / 'models').mkdir(exist_ok=True)
    for leftover in [p for p in out.rglob('*') if p.name in SKIP_NAMES or p.name in SKIP_DIRS]:
        shutil.rmtree(leftover) if leftover.is_dir() else leftover.unlink()
    # seal the app again: no extended attributes (download marks, provenance), its ad-hoc signature over the payload
    subprocess.run(['xattr', '-cr', str(app)], check=True)
    subprocess.run(['codesign', '--force', '--sign', '-', '--timestamp=none', str(app)], check=True,
                   capture_output=True)
    files = [p for p in out.rglob('*') if p.is_file() and not p.is_symlink()]
    print(json.dumps({'payload': str(out), 'files': len(files), 'bytes': sum(p.stat().st_size for p in files),
                      'from_letitedit_iss': len(plan), 'seconds': round(time.time() - t0, 1),
                      'left_out_windows_only': len(skipped)}, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
