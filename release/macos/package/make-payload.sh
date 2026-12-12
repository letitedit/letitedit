#!/usr/bin/env bash
# Puts the tools' payload into the staged letitedit.app (tests/t486/PLAN.md, step 2) and seals the app again.
#
#   BUILD=YYYYMMDD.N APP=<letitedit.app> EDITOR=<editor checkout> release/macos/package/make-payload.sh
#
# Settings (environment): TOOLS (this checkout, holding the data folders git leaves out: fonts/library, assets/emoji
# and icons, the starter music, models/beat-finder), APP (default /Volumes/letitedit-build/out/letitedit.app, as
# build-release.sh leaves it), EDITOR (default /Volumes/letitedit-build/src), WORK (downloads and the npm work folder,
# default ~/Developer/letitedit-mac/payload), VERSION (default 1.0.0-beta-$BUILD). Steps:
#   1. uv 0.12.5 and Node v22.15.1 for Apple chips, downloaded once into $WORK/downloads and checked against their
#      published SHA-256 (pinned here);
#   2. the motion engine's npm packages for the Mac (npm ci --ignore-scripts, as Windows and Linux), with that Node, a
#      home and npm cache of their own, into the checkout's motion/engine/node_modules (git-ignored), which
#      letitedit.iss ships;
#   3. stage_payload.py: Contents/Resources/payload, then the app's ad-hoc seal again.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
TOOLS=${TOOLS:-$(cd "$here/../../.." && pwd)}
APP=${APP:-/Volumes/letitedit-build/out/letitedit.app}
EDITOR=${EDITOR:-/Volumes/letitedit-build/src}
WORK=${WORK:-$HOME/Developer/letitedit-mac/payload}
BUILD=${BUILD:?set BUILD=YYYYMMDD.N}
VERSION=${VERSION:-1.0.0-beta-$BUILD}
DL=$WORK/downloads
UV_VERSION=0.12.5
UV_FILE=uv-aarch64-apple-darwin.tar.gz
UV_SHA256=5bb0e5fe008a773c3dbcb97ff79cd89e1241464fe9d2f986d52ad8f1b037bd62      # its release's .sha256 file
NODE_VERSION=v22.15.1                                                           # the Windows and Linux packages' Node
NODE_FILE=node-$NODE_VERSION-darwin-arm64.tar.gz
NODE_SHA256=d2689b86b17e1b51e76f801ffe2d9acca4225e76eda4b843c3d8438d4a7cd6fe    # nodejs.org's SHASUMS256.txt
export PATH="/usr/bin:/bin:/usr/sbin:/sbin"
mkdir -p "$DL"

fetch() {  # fetch <url> <file> <sha256>
  if [ ! -f "$DL/$2" ] || ! echo "$3  $DL/$2" | shasum -a 256 -c --quiet - 2>/dev/null; then
    curl -fsSL --retry 3 -o "$DL/$2.part" "$1"
    echo "$3  $DL/$2.part" | shasum -a 256 -c --quiet - || { rm -f "$DL/$2.part"; echo "$2: SHA-256 mismatch" >&2; exit 1; }
    mv "$DL/$2.part" "$DL/$2"
  fi
}
echo "1/3 downloads"
fetch "https://github.com/astral-sh/uv/releases/download/$UV_VERSION/$UV_FILE" "$UV_FILE" "$UV_SHA256"
fetch "https://nodejs.org/dist/$NODE_VERSION/$NODE_FILE" "$NODE_FILE" "$NODE_SHA256"
rm -rf "$DL/uv-$UV_VERSION" "$DL/node-$NODE_VERSION"
mkdir -p "$DL/uv-$UV_VERSION" "$DL/node-$NODE_VERSION"
tar -xzf "$DL/$UV_FILE" -C "$DL/uv-$UV_VERSION" --strip-components=1
tar -xzf "$DL/$NODE_FILE" -C "$DL/node-$NODE_VERSION" --strip-components=1
echo "${NODE_VERSION#v}" > "$DL/node-$NODE_VERSION/VERSION"

echo "2/3 motion engine packages"
ENGINE=$WORK/motion-engine
rm -rf "$ENGINE" && mkdir -p "$ENGINE/home"
cp "$TOOLS/motion/engine/package.json" "$TOOLS/motion/engine/package-lock.json" "$ENGINE/"
(cd "$ENGINE" && env -i HOME="$ENGINE/home" PATH="$DL/node-$NODE_VERSION/bin:/usr/bin:/bin" \
  npm_config_cache="$WORK/npm-cache" npm ci --ignore-scripts --no-audit --no-fund --loglevel=error \
  --fetch-retries=5 --fetch-timeout=600000)
rm -rf "$TOOLS/motion/engine/node_modules"
cp -c -R "$ENGINE/node_modules" "$TOOLS/motion/engine/node_modules"

echo "3/3 payload"
/usr/bin/python3 -I "$TOOLS/release/macos/package/stage_payload.py" --app "$APP" --uv "$DL/uv-$UV_VERSION/uv" \
  --node "$DL/node-$NODE_VERSION" --editor "$EDITOR" --build "$BUILD" --version "$VERSION" ${MAC_SETUP:+--mac-setup "$MAC_SETUP"}
du -sh "$APP"
