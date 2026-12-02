r"""Linux recipes for letitedit's model environments, made from the Windows ones in envs.json.

    python3 -I make_linux_envs.py --uv <uv> [--only name,name]

For every environment form in envs.json (cuda, cpu) the Windows list (the exact packages of the build PC's
environment) is resolved again for Linux x86_64 / CPython 3.12 with uv, with its dependencies this time, so the
packages Linux needs and Windows doesn't (the NVIDIA runtime libraries PyTorch's Linux CUDA builds load from pip
packages, triton) come in, pinned:
  - every Windows pin is kept, except the Windows-only packages in DROP;
  - the CPU form takes PyTorch's CPU builds (torch==<v>+cpu from its CPU index): PyPI's Linux torch is the CUDA build;
  - the CUDA form keeps its PyTorch CUDA index and builds (+cuNNN).
The result is <name>/requirements-<form>-linux.txt and, in envs.json, a 'linux' entry in each form (file, index,
packages, download size from the resolved wheels, an installed-size estimate, what was added and left out), which
env_build.py (bridge) uses off Windows in place of the Windows entry. Nothing is installed; only the package indexes
are read. Run it where uv can reach the indexes (letitedit's own builds: a container on the Linux build host).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
TORCH_PKGS = ('torch', 'torchaudio', 'torchvision')
CPU_INDEX = 'https://download.pytorch.org/whl/cpu'
DROP = {'win32-setctime', 'pywin32', 'pywin32-ctypes', 'pywinpty', 'windows-curses', 'comtypes', 'wmi'}
RENAME = {'onnxruntime-directml': 'onnxruntime'}
# bytes on disk per byte downloaded: CPU forms measured on Windows' models env (envs.json); CUDA forms from Windows'
# models CUDA env (8.08 GB installed from 3.66 GB of wheels)
DISK_PER_DOWNLOAD = {'cpu': 4.5, 'cuda': 2.2}
PLATFORM = 'x86_64-manylinux_2_35'       # glibc 2.35: Ubuntu 22.04, the oldest system the package installs on


def name_of(line):
    return re.split(r'[=<>!~ \[;]', line, maxsplit=1)[0].strip().lower().replace('_', '-')


def linux_inputs(lines, form):
    out, dropped = [], []
    for l in lines:
        n = name_of(l)
        if n in DROP:
            dropped.append(l)
            continue
        if n in RENAME:
            l = RENAME[n] + l[len(n):]
        if form == 'cpu' and n in TORCH_PKGS:
            l = re.sub(r'\+[a-z0-9]+$', '', l) + '+cpu'
        out.append(l)
    return out, dropped


def wheel_rank(filename):
    """Lower is better; None when the wheel doesn't run on Linux x86_64 with CPython 3.12."""
    if not filename.endswith('.whl'):
        return None
    parts = filename[:-4].split('-')
    if len(parts) < 5:
        return None
    py, abi, plat = parts[-3], parts[-2], parts[-1]
    if not (plat == 'any' or ('linux' in plat and 'x86_64' in plat)):
        return None
    if abi == 'cp312':
        return 0
    if abi == 'abi3':
        return 1
    if abi == 'none' and ('py3' in py or 'cp312' in py):
        return 2 if plat != 'any' else 3
    return None


def pick(pkg):
    best = None
    for w in pkg.get('wheels') or []:
        fn = w.get('name') or w['url'].rsplit('/', 1)[-1].split('#')[0]
        r = wheel_rank(fn)
        if r is not None and (best is None or r < best[0]):
            best = (r, w)
    if best:
        return best[1], False
    if pkg.get('sdist'):
        return pkg['sdist'], True
    return None, False


def resolve(uv, inputs, index, tmp):
    req = Path(tmp) / 'in.txt'
    req.write_text('\n'.join(inputs) + '\n', encoding='utf-8')
    lock = Path(tmp) / 'pylock.linux.toml'
    cmd = [uv, 'pip', 'compile', str(req), '--format', 'pylock.toml', '--python-version', '3.12',
           '--python-platform', PLATFORM, '-o', str(lock), '--quiet', '--no-header']
    if index:
        cmd += ['--extra-index-url', index, '--index-strategy', 'unsafe-best-match']
    r = subprocess.run(cmd, capture_output=True, text=True, env={'UV_NO_CONFIG': '1', 'PATH': '/usr/bin:/bin',
                                                                  'HOME': tmp, 'UV_CACHE_DIR': str(Path(tmp) / 'c')})
    if r.returncode != 0:
        raise RuntimeError('uv pip compile failed: ' + r.stderr[-2500:])
    return tomllib.loads(lock.read_text(encoding='utf-8')).get('packages', [])


def head_size(url):
    """The file's size from the server, for indexes that don't list it (PyTorch's)."""
    try:
        req = urllib.request.Request(url, method='HEAD', headers={'User-Agent': 'letitedit-make-envs/1'})
        with urllib.request.urlopen(req, timeout=60) as r:
            return int(r.headers.get('Content-Length') or 0) or None
    except Exception:  # noqa: BLE001
        return None


def human(n):
    for unit, k in (('GB', 1 << 30), ('MB', 1 << 20), ('KB', 1 << 10)):
        if n >= k:
            return f'{n / k:.1f} {unit}'
    return f'{n} bytes'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--uv', default='uv')
    ap.add_argument('--only', default='')
    a = ap.parse_args()
    only = [x for x in a.only.split(',') if x]
    path = HERE / 'envs.json'
    doc = json.loads(path.read_text(encoding='utf-8-sig'))
    status = 0
    for name, rec in doc['envs'].items():
        if only and name not in only:
            continue
        for form, v in rec.get('variants', {}).items():
            src = HERE / v['file']
            lines = [l.strip() for l in src.read_text(encoding='utf-8-sig').splitlines()
                     if l.strip() and not l.startswith('#')]
            inputs, dropped = linux_inputs(lines, form)
            index = CPU_INDEX if form == 'cpu' else v.get('index')
            try:
                with tempfile.TemporaryDirectory(prefix='linux-envs-') as tmp:
                    pkgs = resolve(a.uv, inputs, index, tmp)
            except RuntimeError as e:
                print(f'{name} {form}: {e}')
                v.pop('linux', None)
                status = 1
                continue
            pins = sorted(f"{p['name']}=={p['version']}" for p in pkgs)
            total, src_only, unknown, rows = 0, [], [], []
            for p in pkgs:
                w, is_sdist = pick(p)
                if not w:
                    unknown.append(p['name'])
                    continue
                if is_sdist:
                    src_only.append(p['name'])
                size = w.get('size') or (w.get('url') and head_size(w['url']))
                if not size:
                    unknown.append(p['name'])
                    continue
                total += size
                rows.append([f"{p['name']}=={p['version']}", size])
            rows.sort(key=lambda x: -x[1])
            had = {name_of(l) for l in inputs}
            added = sorted(x for x in pins if name_of(x) not in had)
            rel = f'{name}/requirements-{form}-linux.txt'
            (HERE / rel).write_text(
                f'# letitedit model environment "{name}" ({form}, Linux x86_64): {src.name} resolved for Linux / '
                f'CPython 3.12 by release/envs/make_linux_envs.py, {time.strftime("%Y-%m-%d")}.\n'
                f'# Installed with --no-deps by bridge/letitedit/core/env_build.py'
                + (f' (torch from {index})' if index else '') + '.\n' + '\n'.join(pins) + '\n',
                encoding='utf-8', newline='\n')
            v['linux'] = {'file': rel, 'index': index, 'packages': len(pins), 'download_bytes': total,
                          'installed_bytes': None,
                          'installed_bytes_estimate': int(total * DISK_PER_DOWNLOAD.get(form, 3)),
                          'from_source': src_only, 'unknown': unknown, 'largest': rows[:5], 'added': added,
                          'left_out': dropped, 'made': time.strftime('%Y-%m-%d')}
            print(f'{name} {form}: {len(pins)} packages, {human(total)} to download'
                  + (f'; added {len(added)} ({", ".join(added[:6])}{" ..." if len(added) > 6 else ""})' if added else '')
                  + (f'; left out {", ".join(dropped)}' if dropped else '')
                  + (f'; from source: {", ".join(src_only)}' if src_only else '')
                  + (f'; size unknown: {", ".join(unknown)}' if unknown else ''))
    path.write_text(json.dumps(doc, indent=1) + '\n', encoding='utf-8', newline='\n')
    print('->', path)
    return status


if __name__ == '__main__':
    sys.exit(main())
