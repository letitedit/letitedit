#!/usr/bin/env bash
# Builds the Linux package, letitedit-<version>-linux-x86_64.run, on the Linux build host from the staged app folder
# (release/linux/stage.sh) and this tools checkout. Nothing is uploaded or published.
#
#   BUILD=YYYYMMDD.N release/linux/package/make-package.sh
#
# Settings (environment): TASK_DIR (default $HOME/letitedit-build/t392), TOOLS (this checkout, with the data
# folders git leaves out: fonts/library, assets, vfx/library, starter music, models/beat-finder), APP (the staged app,
# default $TASK_DIR/out/app), EDITOR (the editor checkout, for its icon), OUT (default $TASK_DIR/out), VERSION.
# Steps, each heavy one under the host's shared lock (flock) at low priority:
#   1. uv 0.12.5 and Node v22.15.1 for linux-x64, downloaded once into $BASE/downloads and checked against their
#      published SHA-256 (pinned here);
#   2. the motion engine's npm packages for Linux (npm ci --ignore-scripts, as Windows' build.ps1 asks), in a container
#      with no host folders but the engine's own;
#   3. the payload (stage_payload.py), in a container that sees only the checkout (read-only), the app, the downloads
#      and the output folder;
#   4. a tar.xz of it behind header.sh: the .run file, and its SHA-256 beside it.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
BASE=${BASE:-$HOME/letitedit-build}
TASK_DIR=${TASK_DIR:-$BASE/t392}
TOOLS=${TOOLS:-$(cd "$here/../../.." && pwd)}
APP=${APP:-$TASK_DIR/out/app}
EDITOR=${EDITOR:-$BASE/t390/editor}
OUT=${OUT:-$TASK_DIR/out}
BUILD=${BUILD:?set BUILD=YYYYMMDD.N}
VERSION=${VERSION:-1.0.0-$BUILD}
LOCK=${LOCK:-$BASE/dell-heavy.lock}
DL=$BASE/downloads
IMAGE_PY=${IMAGE_PY:-letitedit-t391:base}          # Python 3.14 (stage_payload.py needs 3.12+)
UV_VERSION=0.12.5
UV_FILE=uv-x86_64-unknown-linux-gnu.tar.gz
UV_SHA256=68a509da24b06b4223a1c0175fb5eb5bc79342b76cbeff0cfe51ac3f5b17b6b2      # its release's .sha256 file
NODE_VERSION=v22.15.1                                                           # the Windows package's Node
NODE_FILE=node-$NODE_VERSION-linux-x64.tar.xz
NODE_SHA256=7dca2ab34ec817aa4781e2e99dfd34d349eff9be86e5d5fbaa7e96cae8ee3179    # nodejs.org's SHASUMS256.txt
mkdir -p "$DL" "$OUT"

fetch() {  # fetch <url> <file> <sha256>
  if [ ! -f "$DL/$2" ] || ! echo "$3  $DL/$2" | sha256sum -c --quiet - 2>/dev/null; then
    curl -fsSL -o "$DL/$2.part" "$1"
    echo "$3  $DL/$2.part" | sha256sum -c --quiet - || { rm -f "$DL/$2.part"; echo "$2: SHA-256 mismatch" >&2; exit 1; }
    mv "$DL/$2.part" "$DL/$2"
  fi
}
echo "1/4 downloads"
fetch "https://github.com/astral-sh/uv/releases/download/$UV_VERSION/$UV_FILE" "$UV_FILE" "$UV_SHA256"
fetch "https://nodejs.org/dist/$NODE_VERSION/$NODE_FILE" "$NODE_FILE" "$NODE_SHA256"
rm -rf "$DL/uv-$UV_VERSION" "$DL/node-$NODE_VERSION"
mkdir -p "$DL/uv-$UV_VERSION" "$DL/node-$NODE_VERSION"
tar -xzf "$DL/$UV_FILE" -C "$DL/uv-$UV_VERSION" --strip-components=1
tar -xJf "$DL/$NODE_FILE" -C "$DL/node-$NODE_VERSION" --strip-components=1
echo "${NODE_VERSION#v}" > "$DL/node-$NODE_VERSION/VERSION"

echo "2/4 motion engine packages"
ENGINE=$TASK_DIR/motion-engine
rm -rf "$ENGINE" && mkdir -p "$ENGINE"
cp "$TOOLS/motion/engine/package.json" "$TOOLS/motion/engine/package-lock.json" "$ENGINE/"
nice -n 10 flock "$LOCK" docker run --rm --cpus 4 --memory 2g --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$ENGINE":/engine -v "$DL/node-$NODE_VERSION":/node:ro -w /engine ubuntu:22.04 \
  sh -c 'PATH=/node/bin:$PATH npm ci --ignore-scripts --no-audit --no-fund --loglevel=error --fetch-retries=5 --fetch-timeout=600000'
# the checkout's motion/engine/node_modules (git-ignored) is what letitedit.iss ships; the Linux one replaces it here
rm -rf "$TOOLS/motion/engine/node_modules"
cp -a "$ENGINE/node_modules" "$TOOLS/motion/engine/node_modules"

echo "3/4 payload"
STAGE=$OUT/payload
rm -rf "$STAGE" && mkdir -p "$STAGE"
nice -n 10 flock "$LOCK" docker run --rm --network none --cpus 4 --memory 2g --user "$(id -u):$(id -g)" \
  -e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1 \
  -v "$TOOLS":/tools:ro -v "$APP":/app:ro -v "$DL":/dl:ro -v "$STAGE":/stage \
  -v "$EDITOR":/editor:ro "$IMAGE_PY" \
  python /tools/release/linux/package/stage_payload.py --app /app --uv /dl/uv-$UV_VERSION/uv \
    --node /dl/node-$NODE_VERSION --icon /editor/icons/letitedit/letitedit_icon_256.png --editor /editor \
    --out /stage/letitedit --build "$BUILD" --version "$VERSION"

echo "4/4 archive"
NAME=letitedit-$VERSION-linux-x86_64
files=$(find "$STAGE/letitedit" -type f | wc -l)
bytes=$(du -sb "$STAGE/letitedit" | cut -f1)
nice -n 10 flock "$LOCK" sh -c "tar -C '$STAGE' --owner=0 --group=0 --numeric-owner -cf - letitedit | xz -T4 -6 > '$OUT/$NAME.tar.xz'"
sha=$(sha256sum "$OUT/$NAME.tar.xz" | cut -d' ' -f1)
sed -e "s/@VERSION@/$VERSION/g" -e "s/@FILES@/$files/g" -e "s/@BYTES@/$bytes/g" -e "s/@SHA256@/$sha/g" \
  "$here/header.sh" > "$OUT/$NAME.run"
cat "$OUT/$NAME.tar.xz" >> "$OUT/$NAME.run"
chmod 755 "$OUT/$NAME.run"
rm -f "$OUT/$NAME.tar.xz"
(cd "$OUT" && sha256sum "$NAME.run" > "$NAME.run.sha256")
ls -l "$OUT/$NAME.run"; cat "$OUT/$NAME.run.sha256"
echo "unpacked: $files files, $bytes bytes"
