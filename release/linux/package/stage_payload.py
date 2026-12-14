"""Lays out the Linux package's payload: what the Windows installer ships (release/installer/letitedit.iss, read the
same way file_list.py reads it), with the Linux pieces in place of the Windows ones.

    python3 stage_payload.py --app <out/app> --uv <uv> --node <node folder> --icon <png> --out <payload>
                             --build YYYYMMDD.N
                             [--version 1.0.0-...] [--check]

--check lists the inputs that are missing and stages nothing. Runs on the Linux build host (Python 3.12+), from the
tools checkout; nothing outside --out is changed.

From letitedit.iss: every [Files] line, its source under this checkout ({#Src}) or release/installer (files\\...),
copied to its DestDir under the payload ({app} = the payload's top), its Excludes and recursesubdirs honoured.
Left out (Windows only): the editor and engine (app\\*: the Linux app folder from --app instead), the engine's patched
Windows modules, the WebView2 licence and the Windows libraries' notices, the .vbs/.ps1 launchers and helpers, the Microsoft C++ runtime, uv.exe, node.exe.
In their place: app/ (T390's layout, plus the versioned link app/letitedit-<build>.sh), setup/uv/uv,
motion/node/bin/node, the tool server's package lists for Linux (onnxruntime in place of onnxruntime-directml),
install.sh, uninstall.sh, setup/install_env.sh, the desktop entry and icon, the Linux WRITTEN-OFFER.txt, and
setup/letitedit-install.json.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shutil
import stat
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]                       # the tools checkout
INSTALLER = ROOT / 'release' / 'installer'
sys.path.insert(0, str(INSTALLER))
sys.path.insert(0, str(HERE))
import check_assets  # noqa: E402
import file_list  # noqa: E402  (iss_lines, is_excluded: the Windows installer's own reading)
from activate_version import package_path  # noqa: E402

# Sources the Linux package leaves out (a part of the source as written in letitedit.iss, case-insensitive)
WINDOWS_ONLY = (
    r'{#Src}\Open letitedit.vbs', r'{#Src}\assets\letitedit.ico', r'{#Src}\tools\register-mlt-association.ps1',
    r'{#Src}\app\*', r'{#Src}\app\{#Exe}', r'{#Src}\engine-patches\modules',
    r'{#Src}\src\third_party\webview2', r'{#Src}\bridge\*.ps1',
    r'out\stage\node\node.exe', r'tools\uv\uv.exe', r'tools\vcredist', r'out\stage\install-marker.json',
    r'{#Src}\release\env\requirements-bridge.txt', r'{#Src}\release\env\requirements-bridge-nodeps.txt',
    r'files\README-LETITEDIT.txt', r'files\licences-windows', r'{#Src}\release\source\WRITTEN-OFFER.txt',
)


def windows_only(source):
    s = source.lower()
    return any(s.startswith(w.lower()) for w in WINDOWS_ONLY)


def entries(counts=None):
    """[(source pattern as written, DestDir relative to {app}, DestName or None, excludes, recurse, optional)]"""
    out = []
    for line in file_list.iss_lines(INSTALLER / 'letitedit.iss', counts):
        m = re.match(r'Source: "([^"]+)"', line)
        if not m:
            continue
        dest = re.search(r'DestDir: "([^"]+)"', line)[1]
        name = re.search(r'DestName: "([^"]+)"', line)
        excludes = re.search(r'Excludes: "([^"]+)"', line)
        out.append((m[1], dest.replace('{app}', '').strip('\\').replace('\\', '/'), name[1] if name else None,
                    excludes[1].split(',') if excludes else [], 'recursesubdirs' in line,
                    'skipifsourcedoesntexist' in line))
    return out


EDITOR = None          # --editor: the editor checkout ({#Src}\src on the Windows build PC), for the licences in it


def resolve(source):
    """The source pattern as a path on this system."""
    if EDITOR and source.lower().startswith('{#src}\\src\\'):
        source = str(EDITOR) + '\\' + source[len('{#Src}\\src\\'):]
    s = source.replace('{#Src}', str(ROOT)).replace('\\', '/')
    p = Path(s)
    return p if p.is_absolute() else INSTALLER / p


def expand(source, excludes, recurse):
    """[(file, its path below the pattern's folder)] as ISCC expands the pattern."""
    pattern = resolve(source)
    found = []
    if '*' in pattern.name or '?' in pattern.name:
        base = pattern.parent
        if recurse:
            for directory, _folders, names in os.walk(base, followlinks=True):
                for n in names:
                    if fnmatch.fnmatch(n, pattern.name) and Path(directory, n).is_file():
                        found.append(Path(directory, n))
        elif base.is_dir():
            found = [f for f in base.glob(pattern.name) if f.is_file()]
        found = [f for f in found if not file_list.is_excluded(f, base, excludes)]
        return [(f, f.relative_to(base)) for f in found]
    return [(pattern, Path(pattern.name))] if pattern.is_file() else []


def plan_files(editor, skip_names=(), skip_dirs=frozenset()):
    """Check the actual Linux or Mac copy plan before touching the destination."""
    global EDITOR
    EDITOR = Path(editor) if editor else None
    plan, missing, skipped = [], [], []
    counts = {}
    for source, dest, name, excludes, recurse, optional in entries(counts):
        if windows_only(source):
            skipped.append(source)
            continue
        start = len(plan)
        for file, rel in expand(source, excludes, recurse):
            target = Path(dest) / (name if name else rel)
            if not file_list.portable(file, dest) or file.name in skip_names or skip_dirs.intersection(target.parts):
                continue
            if not package_path(target):
                raise SystemExit(f'The package must leave writable path {target} to the user.')
            plan.append((file, target))
        count = len(plan) - start
        if '*' in source or '?' in source:
            counts[source] = {'portable': count}
        if not count and not optional and not file_list.staged_at_build(resolve(source)):
            missing.append(source)
    actual = {source: totals['portable'] for source, totals in counts.items()}
    missing.extend(file_list.check_counts(actual, skipped, 'portable'))
    gone, total = check_assets.missing(ROOT, {target.as_posix() for _, target in plan})
    if gone:
        missing.append(f'{len(gone)} of {total} named asset files missing from the copy plan; first examples:')
        missing.extend(gone[:5])
    file_list.report_missing(missing)
    return plan, missing, skipped


def copy(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst, follow_symlinks=True)


def linux_requirements(src, dst):
    """The tool server's package list for Linux: Windows' list with onnxruntime in place of onnxruntime-directml (the
    same version: the plain wheel is CPU, as DirectML is Windows only)."""
    text = src.read_text(encoding='utf-8-sig')
    text = re.sub(r'(?m)^onnxruntime-directml==', 'onnxruntime==', text)
    text = text.replace('provides the \'onnxruntime\' module (DirectML + CPU)', "the 'onnxruntime' module (CPU; Linux)")
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(text, encoding='utf-8')


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--app', required=True)
    ap.add_argument('--uv', required=True)
    ap.add_argument('--node', required=True, help='a Node.js linux-x64 release folder (bin/node, LICENSE)')
    ap.add_argument('--out', required=True)
    ap.add_argument('--icon', required=True, help="the editor checkout's icons/letitedit/letitedit_icon_256.png")
    ap.add_argument('--build', required=True, help='the build number, YYYYMMDD.N')
    ap.add_argument('--version', default='')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--editor', help='the editor checkout, for the licences letitedit.iss takes from it')
    a = ap.parse_args(argv)
    if not re.fullmatch(r'\d{8}\.\d+', a.build):
        raise SystemExit('--build must be YYYYMMDD.N')
    version = a.version or f'1.0.0-{a.build}'
    plan, missing, skipped = plan_files(a.editor)
    for need in (Path(a.app) / 'letitedit', Path(a.app) / 'melt', Path(a.uv), Path(a.node) / 'bin' / 'node',
                 Path(a.node) / 'LICENSE', Path(a.icon)):
        if not need.exists():
            missing.append(str(need))
    if a.check or missing:
        print(json.dumps({'files': len(plan), 'missing': missing, 'left_out_windows_only': skipped}, indent=1))
        return 1 if missing else 0

    out = Path(a.out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    t0 = time.time()
    for f, target in plan:
        copy(f, out / target)
    # the app folder (symlinks kept), and the versioned name the tools read the build number from
    shutil.copytree(Path(a.app), out / 'app', symlinks=True)
    (out / 'app' / f'letitedit-{a.build}.sh').symlink_to('letitedit')
    # Python tools: uv, the Linux package lists, the environment builder
    copy(Path(a.uv), out / 'setup' / 'uv' / 'uv')
    for n in ('requirements-bridge.txt', 'requirements-bridge-nodeps.txt'):
        linux_requirements(ROOT / 'release' / 'env' / n, out / 'setup' / 'env' / n)
    for n in ('install_env.sh', 'check_libraries.sh', 'activate_version.py'):
        copy(HERE / n, out / 'setup' / n)
    for n in ('install.sh', 'uninstall.sh', 'README-LINUX.txt'):
        copy(HERE / n, out / n)
    copy(ROOT / 'release' / 'source' / 'WRITTEN-OFFER-linux.txt', out / 'WRITTEN-OFFER.txt')
    copy(HERE / 'letitedit.desktop', out / 'setup' / 'letitedit.desktop')
    copy(Path(a.icon), out / 'setup' / 'letitedit.png')
    # motion clips' Node
    copy(Path(a.node) / 'bin' / 'node', out / 'motion' / 'node' / 'bin' / 'node')
    copy(Path(a.node) / 'LICENSE', out / 'motion' / 'node' / 'LICENSE.txt')
    for p in (out / 'setup' / 'uv' / 'uv', out / 'motion' / 'node' / 'bin' / 'node', out / 'install.sh',
              out / 'uninstall.sh', out / 'setup' / 'install_env.sh'):
        p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    node_version = (Path(a.node) / 'VERSION').read_text().strip() if (Path(a.node) / 'VERSION').is_file() else ''
    marker = {'product': 'letitedit', 'version': version, 'editor': f'letitedit-{a.build}.sh', 'build': a.build,
              'system': 'linux-x86_64', 'built': time.strftime('%Y-%m-%dT%H:%M:%S'), 'python': '3.14.7',
              'node': node_version, 'requirements': 'setup/env/requirements-bridge*.txt'}
    (out / 'setup' / 'letitedit-install.json').write_text(json.dumps(marker, indent=1) + '\n', encoding='utf-8')
    (out / 'models').mkdir(exist_ok=True)
    size = sum(p.stat().st_size for p in out.rglob('*') if p.is_file() and not p.is_symlink())
    print(json.dumps({'payload': str(out), 'files': len(plan), 'bytes': size, 'seconds': round(time.time() - t0, 1),
                      'left_out_windows_only': len(skipped)}, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
