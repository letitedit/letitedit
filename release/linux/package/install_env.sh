#!/bin/sh
# letitedit (Linux): builds the tool server's Python environment inside the install folder (install.sh passes a fresh runtime folder). Everything goes under <root>: Python itself in <root>/python, the packages in <root>/env.
# Nothing is written to the person's own Python, PATH or shell files (uv with no config files, no links on PATH).
#
#   sh <root>/setup/install_env.sh <root>
#
# Packages: <root>/setup/env/requirements-bridge.txt then requirements-bridge-nodeps.txt (--no-deps), the Windows
# lists with onnxruntime in place of onnxruntime-directml (release/linux/package/stage_payload.py). The same steps as
# Windows' setup/install_env.ps1. Log: <root>/setup/install-env.log
set -eu
imports() {
  "$1/bin/python" -I -c "import mcp, numpy, scipy, PIL, pillow_heif, cv2, onnxruntime, fontTools, yaml, soundfile, faster_whisper, kokoro_onnx, huggingface_hub; print('imports OK')"
}
if [ "${1:-}" = --check ]; then imports "$2"; exit; fi
ROOT=${1:?usage: install_env.sh <install folder>}
PYTHON_VERSION=${LETITEDIT_PYTHON_VERSION:-3.14.7}
if [ "$#" = 1 ] && [ -f "$ROOT/.letitedit-versions/current/setup/install.sh" ]; then
  exec sh "$ROOT/setup/install.sh" --dir "$ROOT" --repair --no-ai-setup
fi
SETUP=${2:-"$ROOT/setup"}
if [ -e "$ROOT/env" ] || [ -L "$ROOT/env" ] || [ -e "$ROOT/python" ]; then
  echo 'To repair an installed environment, run the .run installer with --repair.' >&2
  exit 1
fi
LOG="$SETUP/install-env.log"
UV="$SETUP/uv/uv"
ENV_DIR="$ROOT/env"
PY="$ENV_DIR/bin/python"
export UV_NO_CONFIG=1 UV_CACHE_DIR="$SETUP/uv-cache" UV_PYTHON_INSTALL_DIR="$ROOT/python" \
       UV_PYTHON_BIN_DIR="$ROOT/python/bin" UV_PYTHON_PREFERENCE=only-managed UV_LINK_MODE=copy UV_NO_PROGRESS=1 \
       PYTHONUTF8=1
unset VIRTUAL_ENV PYTHONHOME PYTHONPATH

say() { echo "$1"; printf '[%s] %s\n' "$(date +%FT%T)" "$1" >> "$LOG"; }
fail() { say "FAILED: $1 (see $LOG)"; exit 1; }
run() {  # run <what> <uv arguments...>
  what=$1; shift
  echo "> uv $*" >> "$LOG"
  "$UV" "$@" >> "$LOG" 2>&1 || fail "$what"
}

mkdir -p "$SETUP"
echo "letitedit environment build $(date +%FT%T) in $ROOT" > "$LOG"
say "letitedit is setting up its Python tools. This needs the internet and takes a few minutes."
say "Step 1 of 4: getting Python $PYTHON_VERSION (about 30 MB)..."
run 'Python download' python install "$PYTHON_VERSION" --no-bin
BASE=$(ls -d "$ROOT"/python/cpython-"$PYTHON_VERSION"-linux-* 2>/dev/null | while read -r d; do
         [ -L "$d" ] || { [ -x "$d/bin/python3" ] && echo "$d/bin/python3"; }; done | head -n 1)
[ -n "$BASE" ] || fail "Python $PYTHON_VERSION did not arrive"
# Python's own venv, named after the exact Python folder (not uv's cpython-3.14-... link, which is removed)
"$BASE" -I -m venv --without-pip "$ENV_DIR" >> "$LOG" 2>&1 || fail "could not make the tool environment"
[ -x "$PY" ] || fail "could not make the tool environment"
for l in "$ROOT"/python/cpython-*; do [ -L "$l" ] && rm -f "$l"; done
say "Step 2 of 4: getting the packages letitedit's tools use (about 300 MB)..."
run 'packages' pip install --python "$PY" -r "$SETUP/env/requirements-bridge.txt"
say "Step 3 of 4: two speech packages..."
run 'speech packages' pip install --python "$PY" --no-deps -r "$SETUP/env/requirements-bridge-nodeps.txt"
say "Step 4 of 4: checking..."
"$UV" pip freeze --python "$PY" > "$ENV_DIR/installed-packages.txt" 2>/dev/null
if ! scan=$("$PY" -I "$SETUP/env/licence_scan.py" "$ENV_DIR/licences.tsv" 2>&1); then
  echo "$scan" >> "$LOG"; fail "an AGPL package is in the environment: $scan"
fi
echo "$scan" >> "$LOG"
imports "$ENV_DIR" >> "$LOG" 2>&1 || fail "the tools' packages do not load"
rm -rf "$UV_CACHE_DIR"
date +%FT%T > "$ENV_DIR/letitedit-env.ok"
say "Done: the tool environment is ready."
rm -f "$SETUP/setup-problem.json"
exit 0
