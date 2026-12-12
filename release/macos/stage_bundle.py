"""Lays out letitedit.app for macOS (release/macos/LAYOUT.md), the way upstream Shotcut's deploy_mac does
(src/scripts/build-shotcut.sh): the editor's bundle from build-editor.sh, the engine's programs in Contents/MacOS, MLT's
modules and frei0r/LADSPA plugins in Contents/PlugIns, Qt's plugins and QML modules, MLT/Movit/VMAF data in
Contents/Resources, and every library they load copied into Contents/Frameworks and named @rpath/<file> (Qt's
frameworks flattened to <name>.dylib, as upstream does). Libraries of the system (/usr/lib, /System) stay where they
are; any other library outside the bundle stops the staging. Ends with an ad-hoc signature on every binary (arm64
needs one to run at all; T487 signs for distribution).

    python3 -I stage_bundle.py --macbuild ~/Developer/letitedit-mac --editor-src <tools>/src
    python3 -I stage_bundle.py ... --release <build>   # build-release.sh: a release bundle (below)

--release <build> (YYYYMMDD.N) also, before the signatures: keeps every binary's debug information as a .dSYM in
$MACBUILD/dsym (for reading crash reports; never shipped), strips the binaries (strip -S -x), writes the release keys
into Info.plist (CFBundleVersion <build>, CFBundleShortVersionString 1.0.0, LSMinimumSystemVersion 14.0, the purpose
lines macOS shows), adds the icon's 1024-pixel size rendered from the locked vector (render_icon.swift) and clears
every extended attribute.
"""
import argparse
import os
import plistlib
import re
import tempfile
import shutil
import subprocess
import sys

SYSTEM = ('/usr/lib/', '/System/')
QT_PLUGINS = ('generic', 'iconengines', 'imageformats', 'platforms', 'styles', 'tls')
QT_QML = ('Qt', 'QtCore', 'QtMultimedia', 'QtQml', 'QtQuick')
PROGRAMS = ('melt', 'ffmpeg', 'ffprobe', 'ffplay', 'gopro2gpx', 'whisper-cli')
HERE = os.path.dirname(os.path.abspath(__file__))
RELEASE_VERSION = '1.0.0'
MIN_MACOS = '14.0'  # the tools' Python has no macOS 13 wheels (av, onnxruntime, espeakng-loader); the binaries stay 13.0
PURPOSES = {  # what macOS shows when letitedit first reads such a place (footage, projects)
    'NSRemovableVolumesUsageDescription': 'letitedit opens the footage and projects you keep on external drives.',
    'NSNetworkVolumesUsageDescription': 'letitedit opens the footage and projects you keep on network drives.',
    'NSDocumentsFolderUsageDescription': 'letitedit opens the footage and projects you keep in Documents.',
    'NSDesktopFolderUsageDescription': 'letitedit opens the footage and projects you keep on the Desktop.',
    'NSDownloadsFolderUsageDescription': 'letitedit opens the footage and projects you keep in Downloads.',
}


def run(*cmd, check=True):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if check and r.returncode:
        sys.exit(f'stage: {" ".join(cmd)} failed: {r.stderr.strip()}')
    return r.stdout


def is_macho(path):
    if os.path.islink(path) or not os.path.isfile(path) or path.endswith(('.a', '.o')):
        return False
    with open(path, 'rb') as f:
        magic = f.read(4)
    return magic in (b'\xcf\xfa\xed\xfe', b'\xca\xfe\xba\xbe')


def thin(path):
    """Apple Silicon only: a universal file (Qt's) keeps its arm64 slice."""
    archs = run('lipo', '-archs', path).split()
    if archs != ['arm64']:
        if 'arm64' not in archs:
            sys.exit(f'stage: {path} has no arm64 code ({archs})')
        run('lipo', path, '-thin', 'arm64', '-output', path)


def deps_of(path):
    """(install id or None, [load commands' library names])"""
    lines = run('otool', '-arch', 'arm64', '-L', path).splitlines()[1:]
    names = [ln.strip().split(' (compatibility')[0] for ln in lines if ln.strip()]
    ident = run('otool', '-arch', 'arm64', '-D', path).splitlines()
    ident = ident[1].strip() if len(ident) > 1 else None
    if ident and names and names[0] == ident:
        names = names[1:]
    return ident, names


def rpaths_of(path):
    out, result = run('otool', '-arch', 'arm64', '-l', path).splitlines(), []
    for i, ln in enumerate(out):
        if ln.strip() == 'cmd LC_RPATH':
            result.append(out[i + 2].strip().split(' ', 1)[1].split(' (offset')[0])
    return result


class Stager:
    def __init__(self, macbuild, editor_src, release=None):
        self.macbuild = macbuild
        self.release = release
        self.engine = os.path.join(macbuild, 'engine', 'build')
        self.deps = os.path.join(macbuild, 'deps')
        self.qt = os.path.join(macbuild, 'Qt', '6.11.2', 'macos')
        self.editor_src = editor_src
        self.app = os.path.join(macbuild, 'out', 'letitedit.app')
        self.contents = os.path.join(self.app, 'Contents')
        self.fw = os.path.join(self.contents, 'Frameworks')
        self.search = [os.path.join(self.engine, 'lib'), os.path.join(self.deps, 'lib'), os.path.join(self.qt, 'lib'),
                       os.path.join(macbuild, 'build-editor', 'CuteLogger')]  # the editor's own logging library
        self.done = set()

    def resolve(self, name, origin):
        """The file a load command names, outside the bundle."""
        if name.startswith('@rpath/'):
            rel = name[len('@rpath/'):]
            for d in self.search:
                if os.path.exists(os.path.join(d, rel)):
                    return os.path.realpath(os.path.join(d, rel))
            for rp in rpaths_of(origin):
                if rp.startswith('/') and os.path.exists(os.path.join(rp, rel)):
                    return os.path.realpath(os.path.join(rp, rel))
            sys.exit(f'stage: {name} (from {origin}) not found')
        if name.startswith('@loader_path/'):
            return os.path.realpath(os.path.join(os.path.dirname(origin), name[len('@loader_path/'):]))
        if name.startswith('/') and os.path.exists(name):
            return os.path.realpath(name)
        sys.exit(f'stage: {name} (from {origin}) not found')

    def bundled_name(self, name):
        base = os.path.basename(name)
        if '.framework/' in name:  # @rpath/QtCore.framework/Versions/A/QtCore -> QtCore.dylib (upstream's fixlibs)
            return base + '.dylib'
        return base

    def fix(self, path, origin=None):
        """Copies what path loads into Frameworks (recursively) and points path's load commands at @rpath."""
        if path in self.done:
            return
        self.done.add(path)
        os.chmod(path, os.stat(path).st_mode | 0o200)
        thin(path)
        ident, names = deps_of(path)
        changes = []
        for name in names:
            if name.startswith(SYSTEM):
                continue
            target = self.bundled_name(name)
            src = self.resolve(name, origin or path)
            if not src.startswith(tuple(os.path.realpath(d) + '/' for d in self.search)):
                # e.g. Homebrew's libraries, built for the running macOS only (LAYOUT.md: macOS 13.0 and newer)
                sys.exit(f'stage: {path} loads {src}, outside the engine, build-deps.sh and Qt')
            dest = os.path.join(self.fw, target)
            if not os.path.exists(dest):
                shutil.copy2(src, dest)
                os.chmod(dest, 0o755)
                run('install_name_tool', '-id', '@rpath/' + target, dest)
                self.fix(dest, origin=src)
            if name != '@rpath/' + target:
                changes += ['-change', name, '@rpath/' + target]
        if changes:
            run('install_name_tool', *changes, path)
        if ident and path.startswith(self.fw) and ident != '@rpath/' + os.path.basename(path):
            run('install_name_tool', '-id', '@rpath/' + os.path.basename(path), path)
        # run paths: only the bundle's Frameworks folder, relative to this file
        want = '@loader_path/' + os.path.relpath(self.fw, os.path.dirname(path))
        if os.path.dirname(path) == os.path.join(self.contents, 'MacOS'):
            want = '@executable_path/../Frameworks'
        if os.path.dirname(path) == self.fw:
            want = '@loader_path'
        have = rpaths_of(path)
        args = []
        for rp in have:
            if rp != want:
                args += ['-delete_rpath', rp]
        if want not in have:
            args += ['-add_rpath', want]
        if args:
            run('install_name_tool', *args, path)

    def copytree(self, src, dest):
        if os.path.exists(dest):
            shutil.rmtree(dest)
        shutil.copytree(src, dest, symlinks=False)

    def stage(self):
        built = os.path.join(self.macbuild, 'build-editor', 'src', 'letitedit.app')
        if not os.path.isdir(built):
            sys.exit(f'stage: no editor at {built} (run build-editor.sh)')
        if os.path.exists(self.app):
            shutil.rmtree(self.app)
        os.makedirs(os.path.dirname(self.app), exist_ok=True)
        shutil.copytree(built, self.app, symlinks=False)  # the dev bundle's qml/elements links become real folders
        res = os.path.join(self.contents, 'Resources')
        shotcut = os.path.join(res, 'shotcut')
        for d in ('qml', 'filter-sets', 'voices', 'elements'):
            src = os.path.join(self.editor_src, 'src', d) if d == 'qml' else os.path.join(self.editor_src, d)
            self.copytree(src, os.path.join(shotcut, d))
        tr = os.path.join(shotcut, 'translations')
        os.makedirs(tr, exist_ok=True)
        qm_dir = os.path.join(self.macbuild, 'build-editor', 'translations')
        for d in (qm_dir, os.path.join(self.qt, 'translations')):
            if os.path.isdir(d):
                for f in os.listdir(d):
                    if f.endswith('.qm') and (d == qm_dir or f.startswith(('qt_', 'qtbase_'))):
                        shutil.copy2(os.path.join(d, f), tr)
        with open(os.path.join(res, 'qt.conf'), 'w') as f:
            f.write('[Paths]\nPlugins=PlugIns/qt\nQml2Imports=Resources/qml\n')
        shutil.copy2(os.path.join(self.editor_src, 'COPYING'), os.path.join(res, 'COPYING'))

        macos = os.path.join(self.contents, 'MacOS')
        for p in PROGRAMS:
            src = os.path.join(self.engine, 'bin', p)
            if os.path.exists(src):
                shutil.copy2(os.path.realpath(src), os.path.join(macos, p))
            else:
                print(f'stage: {p} not built, left out')
        os.makedirs(self.fw, exist_ok=True)
        plugins = os.path.join(self.contents, 'PlugIns')
        self.copytree(os.path.join(self.engine, 'lib', 'mlt'), os.path.join(plugins, 'mlt'))
        for d in ('frei0r-1', 'ladspa'):
            if os.path.isdir(os.path.join(self.engine, 'lib', d)):
                self.copytree(os.path.join(self.engine, 'lib', d), os.path.join(plugins, d))
        os.makedirs(os.path.join(plugins, 'qt'), exist_ok=True)
        for d in QT_PLUGINS:
            if os.path.isdir(os.path.join(self.qt, 'plugins', d)):
                self.copytree(os.path.join(self.qt, 'plugins', d), os.path.join(plugins, 'qt', d))
        os.makedirs(os.path.join(plugins, 'qt', 'multimedia'), exist_ok=True)
        # only Qt's own macOS media backend (main.cpp sets QT_MEDIA_BACKEND=darwin); its FFmpeg plugin would bring
        # a second FFmpeg (Qt's FFmpeg 7) into the bundle
        shutil.copy2(os.path.join(self.qt, 'plugins', 'multimedia', 'libdarwinmediaplugin.dylib'),
                     os.path.join(plugins, 'qt', 'multimedia'))
        os.makedirs(os.path.join(plugins, 'qt', 'sqldrivers'), exist_ok=True)
        shutil.copy2(os.path.join(self.qt, 'plugins', 'sqldrivers', 'libqsqlite.dylib'),
                     os.path.join(plugins, 'qt', 'sqldrivers'))
        os.makedirs(os.path.join(res, 'qml'), exist_ok=True)
        for d in QT_QML:
            self.copytree(os.path.join(self.qt, 'qml', d), os.path.join(res, 'qml', d))
        for dirpath, dirs, files in os.walk(os.path.join(res, 'qml')):  # static libraries are for building only
            for d in [d for d in dirs if d.startswith('objects-')]:
                shutil.rmtree(os.path.join(dirpath, d))
                dirs.remove(d)
            for f in files:
                if f.endswith(('.a', '.prl', '.o')):
                    os.remove(os.path.join(dirpath, f))
        for d, dest in (('mlt', 'mlt'), ('movit', 'movit'), ('vmaf', 'vmaf')):
            if os.path.isdir(os.path.join(self.engine, 'share', d)):
                self.copytree(os.path.join(self.engine, 'share', d), os.path.join(res, dest))
        fonts = os.path.join(res, 'fonts')
        os.makedirs(fonts, exist_ok=True)
        with open(os.path.join(fonts, 'fonts.conf'), 'w') as f:
            f.write(FONTS_CONF)

        # every binary: its libraries into Frameworks, its load commands and run paths pointed there
        binaries = []
        for top in (macos, plugins, os.path.join(res, 'qml')):
            for dirpath, _, files in os.walk(top):
                binaries += [os.path.join(dirpath, f) for f in sorted(files) if is_macho(os.path.join(dirpath, f))]
        for b in binaries:
            self.fix(b)
        leftover = []
        for dirpath, _, files in os.walk(self.contents):
            for f in files:
                p = os.path.join(dirpath, f)
                if is_macho(p):
                    for name in deps_of(p)[1]:
                        if not name.startswith(SYSTEM + ('@rpath/', '@loader_path/', '@executable_path/')):
                            leftover.append(f'{p}: {name}')
        if leftover:
            sys.exit('stage: libraries outside the bundle:\n  ' + '\n  '.join(leftover[:30]))
        if self.release:
            self.finish_release()
        # ad-hoc signatures (install_name_tool invalidates the linker's; an arm64 binary without one is killed)
        signed = 0
        for dirpath, _, files in os.walk(self.contents):
            for f in files:
                p = os.path.join(dirpath, f)
                if is_macho(p) and os.path.basename(p) != 'letitedit':
                    run('codesign', '--force', '--sign', '-', '--timestamp=none', p)
                    signed += 1
        run('codesign', '--force', '--sign', '-', '--timestamp=none', self.app)
        print(f'stage: {self.app}: {len(binaries)} binaries fixed, {len(os.listdir(self.fw))} libraries in '
              f'Frameworks, {signed + 1} ad-hoc signatures')


    def finish_release(self):
        """dSYMs out, symbols stripped, the release keys in Info.plist, the 1024-pixel icon, no extended attributes."""
        dsym = os.path.join(self.macbuild, 'dsym')
        if os.path.exists(dsym):
            shutil.rmtree(dsym)
        stripped = 0
        for dirpath, _, files in os.walk(self.contents):
            for f in sorted(files):
                p = os.path.join(dirpath, f)
                if not is_macho(p):
                    continue
                rel = os.path.relpath(p, self.contents)
                out = os.path.join(dsym, rel + '.dSYM')
                os.makedirs(os.path.dirname(out), exist_ok=True)
                run('dsymutil', p, '-o', out, check=False)  # a library with no debug map gives an empty one: fine
                run('strip', '-S', '-x', p)
                stripped += 1
        plist_path = os.path.join(self.contents, 'Info.plist')
        with open(plist_path, 'rb') as f:
            info = plistlib.load(f)
        info.update({'CFBundleVersion': self.release, 'CFBundleShortVersionString': RELEASE_VERSION,
                     'LSMinimumSystemVersion': MIN_MACOS, **PURPOSES})
        with open(plist_path, 'wb') as f:
            plistlib.dump(info, f)
        self.icon_1024(os.path.join(self.contents, 'Resources', info.get('CFBundleIconFile', 'letitedit.icns')))
        run('xattr', '-cr', self.app)
        print(f'stage: release {self.release}: {stripped} binaries stripped, debug files in {dsym}; '
              f'Info.plist {RELEASE_VERSION} ({self.release}), macOS {MIN_MACOS}')

    def icon_1024(self, icns):
        """The icon's largest size (512x512@2x) drawn from the locked vector, letitedit_icon.svg, never redrawn."""
        svg = os.path.join(self.editor_src, 'icons', 'letitedit', 'letitedit_icon.svg')
        with tempfile.TemporaryDirectory() as tmp:
            iconset = os.path.join(tmp, 'letitedit.iconset')
            run('iconutil', '-c', 'iconset', '-o', iconset, icns)
            run('swift', os.path.join(HERE, 'render_icon.swift'), svg, os.path.join(iconset, 'icon_512x512@2x.png'),
                '1024')
            run('iconutil', '-c', 'icns', '-o', icns, iconset)


FONTS_CONF = """<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<!-- letitedit's Fontconfig configuration on macOS (release/macos/LAYOUT.md): ffmpeg's drawtext finds fonts by name
     here. A caller can name more folders in ~/Library/Caches/letitedit/fonts.d/*.conf. -->
<fontconfig>
  <dir>/System/Library/Fonts</dir>
  <dir>/Library/Fonts</dir>
  <dir>~/Library/Fonts</dir>
  <cachedir>~/Library/Caches/letitedit/fontconfig</cachedir>
  <include ignore_missing="yes">~/Library/Caches/letitedit/fonts.d</include>
  <config><rescan><int>30</int></rescan></config>
</fontconfig>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--macbuild', required=True)
    ap.add_argument('--editor-src', required=True)
    ap.add_argument('--release', metavar='BUILD', help='a release bundle with this build (YYYYMMDD.N)')
    a = ap.parse_args()
    if a.release and not re.fullmatch(r'\d{8}\.\d+', a.release):
        sys.exit(f'stage: --release wants YYYYMMDD.N, not {a.release}')
    Stager(os.path.abspath(a.macbuild), os.path.abspath(a.editor_src), a.release).stage()


if __name__ == '__main__':
    main()
