#!/usr/bin/env bash
# Stages $MACBUILD/out/letitedit.app (release/macos/LAYOUT.md) from build-editor.sh's bundle and build-engine.sh's
# engine; stage_bundle.py does the work (upstream's deploy_mac, arm64 only, every library inside the bundle).
#   RELEASE=<YYYYMMDD.N>  a release bundle (build-release.sh sets it): debug files out, stripped, release Info.plist.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
TOOLS=$(cd "$HERE/../.." && pwd)
MACBUILD=${MACBUILD:-$HOME/Developer/letitedit-mac}
/usr/bin/python3 -I "$HERE/stage_bundle.py" --macbuild "$MACBUILD" --editor-src "${EDITOR_SRC:-$TOOLS/src}" \
  ${RELEASE:+--release "$RELEASE"}
du -sh "$MACBUILD/out/letitedit.app"
