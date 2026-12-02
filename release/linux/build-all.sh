#!/usr/bin/env bash
# On the Linux build host: the image, the engine, the editor and out/app, one step at a time, each its own container
# under the heavy-job lock (run-in-container.sh), so other jobs get turns in between. Logs: $TASK_DIR/logs/<step>.log.
#   release/linux/build-all.sh [image] [engine] [editor] [stage]     (no arguments: all four, in that order)
#   FROM=<subproject> release/linux/build-all.sh engine ...           resume the engine; ONLY=, CLEAN= likewise (build-engine.sh)
#   KEEP_GOING=1 release/linux/build-all.sh editor                   compile every file, listing every error (build-editor.sh)
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
TASK_DIR=${TASK_DIR:-$HOME/letitedit-build/t390}
mkdir -p "$TASK_DIR/logs"
steps=("$@")
[ ${#steps[@]} -eq 0 ] && steps=(image engine editor stage)
for s in "${steps[@]}"; do
  log="$TASK_DIR/logs/$s.log"
  echo "build-all: $s ($(date -u +%FT%TZ)) -> $log"
  case "$s" in
    image)  "$here/run-in-container.sh" image > "$log" 2>&1 ;;
    engine) "$here/run-in-container.sh" env FROM="${FROM:-}" ONLY="${ONLY:-}" CLEAN="${CLEAN:-}" bash /tools/release/linux/build-engine.sh > "$log" 2>&1 ;;
    editor) "$here/run-in-container.sh" env KEEP_GOING="${KEEP_GOING:-}" bash /tools/release/linux/build-editor.sh > "$log" 2>&1 ;;
    stage)  "$here/run-in-container.sh" bash /tools/release/linux/stage.sh > "$log" 2>&1 ;;
    *) echo "build-all: unknown step $s" >&2; exit 64 ;;
  esac || { echo "build-all: $s FAILED (exit $?), see $log" >&2; tail -30 "$log" >&2; exit 1; }
  echo "build-all: $s done ($(date -u +%FT%TZ))"
done
