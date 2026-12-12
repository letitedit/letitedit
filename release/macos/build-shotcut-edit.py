"""Edits a copy of upstream Shotcut's scripts/build-shotcut.sh for letitedit's macOS engine build (build-engine.sh):
arm64 only, the MacPorts prefix replaced by build-deps.sh's ($LE_DEPS), the job count from $JOBS. Every edit must
match at least once (or exactly as often as stated), so a change upstream stops the build instead of passing silently.

    python3 -I build-shotcut-edit.py <copy of build-shotcut.sh>
"""
import sys

# (old, new, expected count or None for "at least one")
EDITS = [
    # the job count
    ('  MAKEJ=$(( $CPUS + 1 ))\n', '  MAKEJ=${JOBS:-4}\n', 1),
    # arm64 only: no universal binaries
    ("'arm64;x86_64'", 'arm64', None),
    ('-arch arm64 -arch x86_64', '-arch arm64', None),
    # MacPorts' OpenMP and libraries -> build-deps.sh's prefix (OpenMP's headers in include/libomp, its library in lib)
    ('-L /opt/local/lib/libomp', '-L$LE_DEPS/lib', 1),
    ('/opt/local/lib/libomp', '$LE_DEPS/lib', None),
    ('/opt/local/include/libomp', '$LE_DEPS/include/libomp', None),
    ('-I/opt/local/include', '-I$LE_DEPS/include', None),
    ('-L/opt/local/lib', '-L$LE_DEPS/lib', None),
    # FFmpeg: one native build, installed like Linux (upstream builds arm64 and x86_64 and joins them with lipo)
    ('    BUILD[0]="build_ffmpeg_darwin"\n',
     '    CONFIG[0]="${CONFIG[0]} --prefix=$FINAL_INSTALL_DIR"\n    BUILD[0]="make -j$MAKEJ"\n', 1),
    ('    INSTALL[0]="install_ffmpeg_darwin"\n', '    INSTALL[0]="make install"\n', 1),
    # VMAF: one native build (no cross files, no x86_64 build, no lipo)
    (' --cross-file=arm64-darwin', '', 1),
    ('    BUILD[23]="build_vmaf_darwin"\n', '    BUILD[23]="ninja -C libvmaf/build-arm64 -j $MAKEJ"\n', 1),
    ('    cmd rm "$FINAL_INSTALL_DIR"/lib/libvmaf.3.dylib\n'
     '    cmd lipo -create libvmaf/build-arm64/src/libvmaf.3.dylib libvmaf/build-x86_64/src/libvmaf.3.dylib'
     ' -output "$FINAL_INSTALL_DIR"/lib/libvmaf.3.dylib\n', '', 1),
    # MLT: the LADSPA module without LV2 hosting (lilv and its four libraries; letitedit ships no LV2 plugins)
    ('    CONFIG[1]="${CONFIG[1]} -DCMAKE_OSX_ARCHITECTURES=arm64"\n',
     '    CONFIG[1]="${CONFIG[1]} -DCMAKE_OSX_ARCHITECTURES=arm64 -DUSE_LV2=OFF"\n', 1),
    # bigsh0t: its CMakeLists looks for OpenMP in Homebrew's Intel and MacPorts' folders only
    ('  CFLAGS_[19]=$CFLAGS\n  LDFLAGS_[19]=$LDFLAGS\n',
     '  CFLAGS_[19]=$CFLAGS\n  LDFLAGS_[19]=$LDFLAGS\n'
     '  [ "$TARGET_OS" = "Darwin" ] && CXXFLAGS_[19]="$CXXFLAGS -I$LE_DEPS/include/libomp" && LDFLAGS_[19]="$LDFLAGS -L$LE_DEPS/lib"\n', 1),
    # LADSPA plugins: no translations (their gettext would link Homebrew's libintl, built for the running macOS only)
    ('  CONFIG[8]="./configure --prefix=$FINAL_INSTALL_DIR"\n',
     '  CONFIG[8]="./configure --prefix=$FINAL_INSTALL_DIR --disable-nls"\n', 1),
    # x264: Apple's arm64 linker refuses -read_only_relocs
    (' -read_only_relocs suppress', '', 1),
]


def main(path):
    with open(path, encoding='utf-8') as f:
        text = f.read()
    for old, new, count in EDITS:
        found = text.count(old)
        if found == 0 or (count is not None and found != count):
            sys.exit(f'build-shotcut-edit: {old.strip()!r} found {found} times, expected {count or "at least 1"}')
        text = text.replace(old, new)
    if '/opt/local/include' in text.split('function build_ffmpeg_darwin')[0]:
        sys.exit('build-shotcut-edit: a MacPorts include path is left in the configure section')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    print(f'build-shotcut-edit: {len(EDITS)} edits applied to {path}')


if __name__ == '__main__':
    main(sys.argv[1])
