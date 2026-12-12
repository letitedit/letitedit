#!/usr/bin/env bash
# Builds the letitedit editor for macOS (arm64, macOS 13.0+) from the editor checkout (default: <tools>/src) against
# the engine build-engine.sh installed and Qt 6.11.2. The same settings as the Windows build (build.ps1:
# RelWithDebInfo, version 26.9.27); upstream's macOS build adds nothing else. Build tree: $MACBUILD/build-editor
# (the bundle: $MACBUILD/build-editor/src/letitedit.app). Then stage.sh lays out $MACBUILD/out/letitedit.app.
#   KEEP_GOING=1  list every compile error in one pass.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
TOOLS=$(cd "$HERE/../.." && pwd)
MACBUILD=${MACBUILD:-$HOME/Developer/letitedit-mac}
EDITOR=${EDITOR_SRC:-$TOOLS/src}
JOBS=${JOBS:-4}
PREFIX="$MACBUILD/engine/build"
DEPS="$MACBUILD/deps"
QTDIR=${QTDIR:-$MACBUILD/Qt/6.11.2/macos}
BUILD="$MACBUILD/build-editor"
[ -f "$PREFIX/lib/pkgconfig/mlt++-7.pc" ] || { echo "build-editor: no engine at $PREFIX (run build-engine.sh first)" >&2; exit 1; }
export MACOSX_DEPLOYMENT_TARGET=13.0
export PATH="/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export PKG_CONFIG_PATH="$PREFIX/lib/pkgconfig:$DEPS/lib/pkgconfig:$DEPS/share/pkgconfig"
export PKG_CONFIG_LIBDIR="$PKG_CONFIG_PATH"  # never Homebrew's libraries (built for the running macOS only)
cmake -S "$EDITOR" -B "$BUILD" -G Ninja \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo -DSHOTCUT_VERSION=26.9.27 \
  -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_OSX_DEPLOYMENT_TARGET=13.0 \
  -DCMAKE_PREFIX_PATH="$QTDIR;$PREFIX;$DEPS" -DCMAKE_INSTALL_PREFIX="$BUILD/install" \
  -DCLANG_FORMAT=OFF -DBUILD_DOCS=OFF
cmake --build "$BUILD" -j "$JOBS" ${KEEP_GOING:+-- -k 0}
echo "build-editor: built $BUILD/src/letitedit.app"
