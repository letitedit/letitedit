#!/usr/bin/env bash
# Builds the letitedit editor (the read-only checkout at /editor, branch letitedit or a task branch) against the engine
# build-engine.sh installed, inside the build image (run through run-in-container.sh; release/linux/README.md).
# The same settings as the Windows build (build.ps1: RelWithDebInfo, version 26.9.27) plus upstream's Linux switch
# BUILD_MINIMAL_MEDIA_BACKEND=ON. Build tree: /work/build-editor. Then stage.sh lays out /out/app.
set -euo pipefail
JOBS=${JOBS:-4}
PREFIX=/work/engine/Shotcut/Shotcut.app
BUILD=/work/build-editor
[ -f "$PREFIX/lib/pkgconfig/mlt++-7.pc" ] || { echo "build-editor: no engine at $PREFIX (run build-engine.sh first)" >&2; exit 1; }
export PKG_CONFIG_PATH="$PREFIX/lib/pkgconfig"
export LD_LIBRARY_PATH="$PREFIX/lib:$QTDIR/lib"
cmake -S /editor -B "$BUILD" -G Ninja \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo -DSHOTCUT_VERSION=26.9.27 \
  -DCMAKE_PREFIX_PATH="$QTDIR;$PREFIX" -DCMAKE_INSTALL_PREFIX="$PREFIX" \
  -DBUILD_MINIMAL_MEDIA_BACKEND=ON -DCLANG_FORMAT=OFF -DBUILD_DOCS=OFF
cmake --build "$BUILD" -j "$JOBS" ${KEEP_GOING:+-- -k 0}
echo "build-editor: built $BUILD/src/shotcut"
