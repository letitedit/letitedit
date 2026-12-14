"""Expand the installer's inputs. --check omits the long file list; only --write updates payload-counts.json.

From a complete Windows build checkout: python -I release/installer/file_list.py --check
For an intentional change use --write instead, inspect the diff and submit it with the change for review.
Counts cover each wildcard after exclusions and the distinct sources in starter-music.iss. Windows-only extensions
are discounted for Linux and Mac. Additions are allowed. Never refresh the counts to repair an incomplete checkout.
"""
import argparse
import fnmatch
import json
import os
import re
import sys
from pathlib import Path, PureWindowsPath

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PINS = HERE / 'payload-counts.json'
WINDOWS_SUFFIXES = {'.ps1', '.vbs', '.cmd', '.bat', '.exe', '.dll'}
RESTORE = {
    'fonts/library/': 'bundled Google Fonts and licences (fonts/catalog.json)',
    'music-library/': 'starter music: copy each song to its exact case-sensitive Source path in '
                      'release/installer/starter-music.iss. On Linux use both "Loyalty Freak Music" and '
                      '"Loyalty freak music", even if Windows shows only one folder.',
    'assets/emoji/': 'Fluent emoji (assets/README.md)',
    'assets/icons/': 'Tabler icons (assets/README.md)',
    'assets/sfx/': 'sound effects, including library, kenney and synth (assets/README.md)',
    'models/beat-finder/': 'beat-finder model (Beat This! ONNX from tools/music/export_beat_finder.py and shrink_beat_finder.py)',
}


def portable(file, dest):
    """Files in a shared folder that Linux and macOS keep, including complete skills and Codex plugins."""
    return file.suffix.lower() not in WINDOWS_SUFFIXES or dest.split('/')[0] in ('skills', 'codex')


def check_counts(counts, skipped=(), platform='windows'):
    """Check each wildcard and the starter include separately so unrelated additions cannot hide losses."""
    if not PINS.is_file():
        return [f'Missing {PINS.name}; restore it from git before building.']
    pins = json.loads(PINS.read_text(encoding='utf-8-sig'))
    errors = []
    for source, actual in counts.items():
        if source not in pins:
            errors.append(f'{source}: no reviewed count in {PINS.name}')
            continue
        expected = pins[source][platform]
        if actual < expected:
            loss = expected - actual
            unit = 'file' if loss == 1 else 'files'
            errors.append(f'{source}: missing {loss} {unit} (expected {expected}, found {actual})')
    for source in sorted(pins.keys() - counts.keys() - set(skipped)):
        errors.append(f'{source}: pattern removed from installer; review {PINS.name}')
    return errors


def report_missing(missing):
    folders = set()
    for problem in missing:
        print(f'BLOCK: {problem}', file=sys.stderr)
        relative = problem.replace('\\', '/').removeprefix('{#Src}/')
        folders.update(folder for folder in RESTORE if relative.startswith(folder))
    if folders:
        print('Git omits release data. Restore these folders from the complete Windows build source tree '
              'into this checkout:', file=sys.stderr)
        for folder in sorted(folders):
            print(f'  {folder}: {RESTORE[folder]}', file=sys.stderr)


def is_excluded(file, source_root, patterns):
    parts = file.relative_to(source_root).parts
    prefixes = ['/'.join(parts[:length]).lower() for length in range(1, len(parts) + 1)]
    for pattern in patterns:
        pattern = pattern.replace('\\', '/').lower()
        candidates = prefixes if pattern.startswith('/') else [part.lower() for part in parts]
        pattern = pattern.lstrip('/')
        if any(fnmatch.fnmatchcase(candidate, pattern) for candidate in candidates):
            return True
    return False


def allowed_roots(root=ROOT):
    """The source folder, and in a git worktree also its main checkout: a worktree build reaches the git-ignored
    inputs (app, models, fonts ...) through junctions to it (tests/t369/build_root.py)."""
    roots = [root]
    git = root / '.git'
    if git.is_file():
        text = git.read_text(encoding='utf-8-sig').strip()
        if text.startswith('gitdir:'):
            gitdir = Path(text.split(':', 1)[1].strip())
            if gitdir.parent.name == 'worktrees' and gitdir.parent.parent.name == '.git':
                roots.append(gitdir.parent.parent.parent.resolve())
    return roots


def staged_at_build(pattern, installer=HERE):
    """True for a file build.ps1 writes into out\\stage (the install marker or Node), absent before staging."""
    return installer / 'out' / 'stage' in pattern.parents


def iss_lines(path, counts=None):
    """The script's lines with each #include "file" (relative to the script) put in its place, as ISCC reads it."""
    lines = []
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        included = re.match(r'\s*#include\s+"([^"]+)"', line)
        lines += iss_lines(path.parent / included[1], counts) if included else [line]
    if counts is not None and path.name == 'starter-music.iss':
        sources = {match[1].replace('\\', '/') for line in lines if (match := re.match(r'Source: "([^"*?]+)"', line))}
        counts[path.name] = {'windows': len({PureWindowsPath(source) for source in sources}), 'portable': len(sources)}
    return lines


def shipped(root=ROOT, counts=None):
    """([(file, where it is installed, relative to the install folder)], patterns that matched nothing, the staged files
    that aren't there yet), as letitedit.iss names them."""
    roots = allowed_roots(root)
    installer = root / 'release' / 'installer'
    # the promoted editor, or the staged one build.ps1 -Exe packages
    executable = os.environ.get('LETITEDIT_INSTALLER_EXE')
    marker = root / 'app/ai-assist-executable.txt'
    if not executable and marker.is_file():
        executable = Path(marker.read_text(encoding='utf-8-sig').strip()).name
    result = []
    missing = []
    unstaged = []
    section = ''
    for line in iss_lines(installer / 'letitedit.iss', counts):
        header = re.match(r'\s*\[(\w+)\]', line)
        section = header[1] if header else section
        match = re.match(r'Source: "([^"]+)"', line)
        if not match:
            if section == 'Files' and not header and line.strip() and line.lstrip()[0] not in ';#':
                raise ValueError('A [Files] line this list cannot read: ' + line)
            continue
        if '{#Exe}' in match[1] and not executable:
            if counts is None:
                raise ValueError(f'No editor selected in {marker}')
            missing.append('app/ai-assist-executable.txt: no editor selected; supply -Exe to build.ps1')
            continue
        source = match[1].replace('{#Src}', str(root)).replace('{#Exe}', executable or '')
        pattern = Path(source.replace('\\', '/'))
        if not pattern.is_absolute():
            pattern = installer / pattern
        dest = re.search(r'DestDir: "([^"]+)"', line)[1].replace('{app}', '').strip('\\').replace('\\', '/')
        name = re.search(r'DestName: "([^"]+)"', line)
        excludes = re.search(r'Excludes: "([^"]+)"', line)
        excluded = excludes[1].split(',') if excludes else []
        matches = []
        wildcard = '*' in pattern.name or '?' in pattern.name
        if wildcard:
            if 'recursesubdirs' in line:
                for directory, folders, names in os.walk(pattern.parent, followlinks=True):
                    for folder in folders:
                        link = Path(directory, folder)
                        if (link.is_symlink() or (os.name == 'nt' and link.is_junction())) and not any(
                                link.resolve().is_relative_to(root) for root in roots[1:]):
                            raise ValueError('Installer follows a junction: ' + str(link))
                    matches.extend(Path(directory, name) for name in names
                                   if fnmatch.fnmatch(name, pattern.name) and Path(directory, name).is_file())
            else:
                matches = [file for file in pattern.parent.glob(pattern.name) if file.is_file()]
        elif pattern.is_file():
            matches = [pattern]
        matches = [file for file in matches if not is_excluded(file, pattern.parent, excluded)]
        if wildcard and counts is not None:
            counts[match[1]] = {'windows': len(matches), 'portable': sum(portable(file, dest) for file in matches)}
        if not matches and 'skipifsourcedoesntexist' not in line:
            absent = unstaged if staged_at_build(pattern, installer) else missing
            absent.append(match[1] if counts is not None else str(pattern))
        for file in matches:
            if not any(file.resolve().is_relative_to(root) for root in roots):
                raise ValueError('Installer source outside letitedit: ' + str(file))
            target = name[1] if name else file.relative_to(pattern.parent).as_posix()
            result.append((str(file), f'{dest}/{target}'.lstrip('/')))
    return result, missing, unstaged


def collect():
    """(files the installer ships, patterns that matched nothing)."""
    result, missing, _ = shipped()
    return [file for file, _ in result], missing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT, help='Windows build source tree (read only)')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--write', action='store_true', help='replace the reviewed counts beside this script')
    args = parser.parse_args()
    counts = {}
    result, missing, _ = shipped(args.root.resolve(), counts)
    actual = {source: totals['windows'] for source, totals in counts.items()}
    if args.write:
        if not missing:
            PINS.write_text(json.dumps(counts, indent=2, sort_keys=True) + '\n', encoding='utf-8')
            print(f'Updated {PINS.name}; review the changes before committing.')
    else:
        missing.extend(check_counts(actual))
        report = {'dry_run': True, 'files': len(result), 'missing': missing, 'counts': actual}
        if not args.check:
            report['sources'] = [file for file, _ in result]
        print(json.dumps(report, indent=2))
    if missing:
        report_missing(missing)
        raise SystemExit(1)


if __name__ == '__main__':
    main()
