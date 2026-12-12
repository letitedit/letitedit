"""Lists every Mach-O file (program, library, plugin, loadable module) under a folder: what T487 signs, in its order.

    python3 -I macho_inventory.py <letitedit.app or the mounted disk image> [--out inventory.tsv]

Columns: path (relative), kind (executable, dylib, bundle), archs, signature (adhoc, linker-adhoc, a Developer ID's
authority, or none), runtime (hardened runtime flag), order (T487's signing step, tests/t486/PLAN.md 2.9: 2 the
payload's programs, 3 the libraries and plugins inside the app, 4 the helper programs in Contents/MacOS, 5 the app),
origin (ours: built by release/macos; qt: Qt's binaries; payload: a third-party program the payload carries as its
makers ship it), bytes. Read-only.
"""
import argparse
import os
import subprocess
import sys

KINDS = {2: 'executable', 6: 'dylib', 8: 'bundle'}   # Mach-O file types (MH_EXECUTE, MH_DYLIB, MH_BUNDLE)


def macho_type(path):
    if os.path.islink(path) or not os.path.isfile(path):
        return None
    with open(path, 'rb') as f:
        head = f.read(32)
        if head[:4] == b'\xcf\xfa\xed\xfe':
            return int.from_bytes(head[12:16], 'little')
        if head[:4] == b'\xca\xfe\xba\xbe' and 0 < int.from_bytes(head[4:8], 'big') < 20:   # universal, not Java
            f.seek(int.from_bytes(head[16:20], 'big'))       # the first architecture's Mach-O header
            inner = f.read(16)
            if inner[:4] == b'\xcf\xfa\xed\xfe':
                return int.from_bytes(inner[12:16], 'little')
    return None


def signature(path):
    r = subprocess.run(['codesign', '-dvv', path], capture_output=True, text=True)
    text = r.stderr
    if 'not signed at all' in text:
        return 'none', ''
    auth = [ln.split('=', 1)[1] for ln in text.splitlines() if ln.startswith('Authority=')]
    flags = next((ln for ln in text.splitlines() if ln.startswith('CodeDirectory')), '')
    runtime = 'yes' if 'runtime' in flags else 'no'
    if auth:
        return auth[0], runtime
    return ('linker-adhoc' if 'linker-signed' in flags else 'adhoc'), runtime


def archs(path):
    r = subprocess.run(['lipo', '-archs', path], capture_output=True, text=True)
    return r.stdout.strip().replace(' ', ',') or '?'


def classify(rel):
    low = rel.lower()
    if '/resources/payload/' in '/' + low:
        return 2, 'payload'
    if low.endswith('contents/macos/letitedit'):
        return 5, 'ours'
    if '/contents/macos/' in '/' + low:
        return 4, 'ours'
    name = os.path.basename(low)
    qt = name.startswith('libqt6') or name.startswith('qt') or '/plugins/qt/' in low or '/resources/qml/' in low
    return 3, 'qt' if qt else 'ours'


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('folder')
    ap.add_argument('--out')
    a = ap.parse_args(argv)
    rows = []
    for d, _, names in os.walk(a.folder):
        for n in sorted(names):
            p = os.path.join(d, n)
            t = macho_type(p)
            if t is None:
                continue
            rel = os.path.relpath(p, a.folder)
            sig, runtime = signature(p)
            order, origin = classify(rel)
            rows.append((rel, KINDS.get(t, f'type{t}'), archs(p), sig, runtime, str(order), origin,
                         str(os.path.getsize(p))))
    rows.sort(key=lambda r: (int(r[5]), r[0]))
    text = '\t'.join(('path', 'kind', 'archs', 'signature', 'runtime', 'order', 'origin', 'bytes')) + '\n'
    text += ''.join('\t'.join(r) + '\n' for r in rows)
    if a.out:
        with open(a.out, 'w', encoding='utf-8') as f:
            f.write(text)
    counts = {}
    for r in rows:
        counts[(r[5], r[6], r[1])] = counts.get((r[5], r[6], r[1]), 0) + 1
    for k in sorted(counts):
        print('order %s %-7s %-10s %d' % (k[0], k[1], k[2], counts[k]))
    print(f'{len(rows)} Mach-O files under {a.folder}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
