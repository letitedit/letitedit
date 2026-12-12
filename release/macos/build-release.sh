#!/usr/bin/env bash
# The release build of letitedit.app at a neutral path (tests/t486/PLAN.md, 2.8): a sparse APFS disk image, kept in
# ~/Developer/letitedit-mac and mounted (no administrator needed, hidden from Finder) at /Volumes/letitedit-build,
# holds the whole build: the tools and editor sources as committed, Qt, the libraries, the engine, the editor and the
# staged app, with HOME and TMPDIR inside it. Every configured prefix, FFmpeg's configure line and every source file
# name compiled in then read /Volumes/letitedit-build/... on any Mac, never the build user's folder. Then the five
# steps of README.md, the last one as a release (stage_bundle.py --release: dSYMs out, stripped, release Info.plist).
# The image is detached at the end (KEEP_MOUNTED=1 keeps it mounted).
#
#   release/macos/build-release.sh                  # sync the sources, then every step (cold: about 40 min)
#   STEPS="sync build-editor stage" release/macos/build-release.sh   # only these steps, in this order
#   release/macos/build-release.sh attach|detach    # mount or unmount the image only
#
#   BUILD=YYYYMMDD.N   the build (default: today's date, .1)          JOBS=4   compile jobs
#   TOOLS_REF=<rev>    the tools commit to build from (default HEAD of the checkout holding this script)
#   EDITOR_GIT=<dir>   the editor's git checkout (default <tools>/src); EDITOR_REF=<rev> (default its HEAD)
#   IMAGE=<file>       the disk image (default ~/Developer/letitedit-mac/letitedit-build.sparsebundle, 80 GB at most)
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
TOOLS=$(cd "$HERE/../.." && pwd)
VOL=letitedit-build
MNT=/Volumes/$VOL
IMAGE=${IMAGE:-$HOME/Developer/letitedit-mac/letitedit-build.sparsebundle}
BUILD=${BUILD:-$(date +%Y%m%d).1}
JOBS=${JOBS:-4}
TOOLS_REF=${TOOLS_REF:-HEAD}
EDITOR_GIT=${EDITOR_GIT:-$TOOLS/src}
EDITOR_REF=${EDITOR_REF:-HEAD}
STEPS=${STEPS:-sync get-qt build-deps build-engine build-editor stage}

mounted() { [ -d "$MNT" ] && mount | grep -q " on $MNT (apfs"; }

attach() {
  if mounted; then return 0; fi
  [ -e "$MNT" ] && { echo "build-release: $MNT exists but is not our image; detach it first" >&2; exit 1; }
  if [ ! -e "$IMAGE" ]; then
    mkdir -p "$(dirname "$IMAGE")"
    hdiutil create -quiet -size 80g -type SPARSEBUNDLE -fs APFS -volname "$VOL" "$IMAGE"
  fi
  hdiutil attach -quiet -nobrowse -noautoopen -owners on "$IMAGE"
  mounted || { echo "build-release: the image did not mount at $MNT" >&2; exit 1; }
  touch "$MNT/.metadata_never_index"  # no Spotlight indexing of the build
  mkdir -p "$MNT/home" "$MNT/tmp" "$MNT/logs"
}

detach() {
  mounted || return 0
  sync
  hdiutil detach -quiet "$MNT" || { sleep 5; hdiutil detach -quiet "$MNT"; }
}

# A committed tree into $MNT/<dest>: unchanged files are left as they are (checksums, no times kept), so a changed
# file is newer than the build's objects and an unchanged one rebuilds nothing.
sync_tree() {  # git dir, rev, dest
  local tmp="$MNT/tmp/export-$3"
  rm -rf "$tmp" && mkdir -p "$tmp" "$MNT/$3"
  git -C "$1" archive --format=tar "$2" | tar -x -C "$tmp"
  rsync -rlpc --delete "$tmp/" "$MNT/$3/"
  rm -rf "$tmp"
  echo "build-release: $3 = $(git -C "$1" rev-parse "$2") ($1)"
}

case "${1:-}" in
  attach) attach; echo "build-release: $MNT mounted"; exit 0 ;;
  detach) detach; echo "build-release: $MNT detached"; exit 0 ;;
  "") ;;
  *) echo "build-release: unknown argument $1 (attach, detach or none)" >&2; exit 64 ;;
esac
[[ "$BUILD" =~ ^[0-9]{8}\.[0-9]+$ ]] || { echo "build-release: BUILD wants YYYYMMDD.N, not $BUILD" >&2; exit 64; }
[ -d "$EDITOR_GIT/.git" ] || [ -f "$EDITOR_GIT/.git" ] || { echo "build-release: no editor checkout at $EDITOR_GIT (EDITOR_GIT=)" >&2; exit 1; }

attach
[ -n "${KEEP_MOUNTED:-}" ] || trap detach EXIT
L="$MNT/logs"
echo "$(date '+%F %T') build $BUILD, steps: $STEPS" >> "$L/steps.txt"
for step in $STEPS; do
  echo "$(date +%T) start $step" >> "$L/steps.txt"
  if [ "$step" = sync ]; then
    sync_tree "$TOOLS" "$TOOLS_REF" tools > "$L/sync.log" 2>&1
    sync_tree "$EDITOR_GIT" "$EDITOR_REF" src >> "$L/sync.log" 2>&1
    rc=$?
  else
    set +e
    env -i HOME="$MNT/home" TMPDIR="$MNT/tmp/" PATH="/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin" \
      LANG=en_US.UTF-8 USER=builder LOGNAME=builder MACBUILD="$MNT" JOBS="$JOBS" EDITOR_SRC="$MNT/src" \
      RELEASE="$BUILD" /usr/bin/time -l bash "$MNT/tools/release/macos/$step.sh" > "$L/$step.log" 2>&1
    rc=$?
    set -e
  fi
  echo "$(date +%T) end $step rc=$rc" >> "$L/steps.txt"
  [ $rc -eq 0 ] || { echo "build-release: $step failed (rc $rc): $L/$step.log" >&2; tail -20 "$L/$step.log" >&2; exit $rc; }
done
echo "build-release: $MNT/out/letitedit.app, build $BUILD"
