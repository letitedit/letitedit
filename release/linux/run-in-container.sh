#!/usr/bin/env bash
# Runs one build step on the Linux build host inside the build image (release/linux/README.md).
#
#   release/linux/run-in-container.sh image                build (or refresh) the image from release/linux/Dockerfile
#   release/linux/run-in-container.sh <command> [args...]  run a command in a fresh container, e.g. build-all.sh
#
# Every step runs under the host's shared heavy-job lock ($BASE/dell-heavy.lock, flock) and starts only when the host
# has MIN_FREE_MB of memory available (it waits up to WAIT_MIN minutes). The container gets at most 4 CPUs and 4 GB,
# runs as the calling user (not root), at nice 10, and sees only these folders:
#   /work   $WORK   (read-write: sources, build trees, the engine's install prefix, a home folder)
#   /tools  $TOOLS  (read-only: this repository's checkout, for release/linux and the MLT patches)
#   /editor $EDITOR (read-only: the editor's checkout)
#   /out    $OUT    (read-write: out/app, the staged result)
# Never the host's home folder, ssh keys, git credentials, config or the Docker socket; never --privileged.
set -euo pipefail

BASE=${BASE:-$HOME/letitedit-build}
TASK_DIR=${TASK_DIR:-$BASE/t390}
WORK=${WORK:-$TASK_DIR/work}
TOOLS=${TOOLS:-$TASK_DIR/tools}
EDITOR=${EDITOR:-$TASK_DIR/editor}
OUT=${OUT:-$BASE/out}
IMAGE=${IMAGE:-letitedit-linux-build:ubuntu22.04-qt6.11.2}
LOCK=${LOCK:-$BASE/dell-heavy.lock}
MIN_FREE_MB=${MIN_FREE_MB:-6144}
WAIT_MIN=${WAIT_MIN:-60}
JOBS=${JOBS:-4}
here="$(cd "$(dirname "$0")" && pwd)"

wait_for_memory() {
  local waited=0 avail
  while :; do
    avail=$(free -m | awk '/^Mem:/{print $7}')
    [ "$avail" -ge "$MIN_FREE_MB" ] && return 0
    if [ "$waited" -ge "$WAIT_MIN" ]; then
      echo "run-in-container: only ${avail} MB available after ${WAIT_MIN} min (need ${MIN_FREE_MB}); not starting" >&2
      exit 75
    fi
    echo "run-in-container: ${avail} MB available, waiting for ${MIN_FREE_MB}" >&2
    sleep 60
    waited=$((waited + 1))
  done
}

mkdir -p "$WORK/home" "$OUT"
if [ "${1:-}" = image ]; then
  wait_for_memory
  exec nice -n 10 flock "$LOCK" docker build -t "$IMAGE" "$here"
fi

[ $# -ge 1 ] || { echo "usage: $0 image | <command> [args...]" >&2; exit 64; }
wait_for_memory
exec nice -n 10 flock "$LOCK" docker run --rm --init \
  --name "letitedit-t390-$$" \
  --cpus 4 --memory 4g --memory-swap 4g --cpu-shares 256 --pids-limit 4096 \
  --user "$(id -u):$(id -g)" \
  -e HOME=/work/home -e JOBS="$JOBS" \
  -v "$WORK":/work -v "$TOOLS":/tools:ro -v "$EDITOR":/editor:ro -v "$OUT":/out \
  -w /work \
  "$IMAGE" nice -n 10 "$@"
