#!/usr/bin/env bash
# Installs Qt 6.11.2 for macOS (the Windows and Linux builds' version) from the Qt Project's own open-source binaries
# (download.qt.io, LGPL-3.0/GPL-3.0; no Qt account) with aqtinstall 3.3.0 (MIT), run by uv from Homebrew, into
# $MACBUILD/Qt/6.11.2/macos. The binaries are universal (arm64 and x86_64) with a minimum of macOS 13.0, which is why
# the whole build targets macOS 13.0. The modules: what the editor and MLT's qt6/glaxnimate modules link
# (src/CMakeLists.txt) plus what upstream's deploy_mac copies, as release/linux/Dockerfile installs.
# Then, as the Linux image does: Qt's package carries FFmpeg 7's libraries for Qt Multimedia's FFmpeg plugin, with
# unversioned development links (libavcodec.dylib ...) in its lib folder; MLT's search (given Qt's folder as a
# prefix, as upstream's script does) linked those before the engine's own FFmpeg (undefined sws_free_context). The
# links go; the versioned libraries stay (the bundle leaves Qt's FFmpeg plugin out: stage_bundle.py).
set -euo pipefail
MACBUILD=${MACBUILD:-$HOME/Developer/letitedit-mac}
export PATH="/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export UV_CACHE_DIR="$MACBUILD/cache/uv" UV_TOOL_DIR="$MACBUILD/cache/uv-tools" UV_PYTHON_DOWNLOADS=never
QTDIR="$MACBUILD/Qt/6.11.2/macos"
if [ ! -e "$QTDIR/lib/QtCore.framework" ]; then
  uvx --python /usr/bin/python3 --from aqtinstall==3.3.0 aqt install-qt mac desktop 6.11.2 clang_64 -O "$MACBUILD/Qt" \
    -m qtcharts qtmultimedia qtwebsockets qtimageformats qtshadertools
fi
cd "$QTDIR/lib"
rm -f libavcodec.dylib libavformat.dylib libavutil.dylib libswresample.dylib libswscale.dylib libavfilter.dylib \
  libavdevice.dylib
if ls lib*av*.dylib lib*sw*.dylib 2>/dev/null | grep -v '\.[0-9][0-9.]*dylib$'; then
  echo "get-qt: unversioned FFmpeg links left in $QTDIR/lib" >&2; exit 1
fi
echo "get-qt: Qt 6.11.2 ready at $QTDIR"
