#!/bin/sh
# letitedit (macOS): builds the tool server's Python inside the tools folder (setup.sh passes a fresh runtime folder).
# Everything goes under <runtime>: Python itself in <runtime>/python, the packages in <runtime>/env. Nothing is written
# to the person's own Python, PATH or shell files (uv with no config files, no links on PATH). No developer tools.
#
#   sh install_env.sh <runtime folder> <setup folder>     build
#   sh install_env.sh --check <environment>               do the tools' packages load?
#   sh <tools folder>/setup/install_env.sh <tools folder> repair: runs setup.sh --repair
#
# Packages: <setup>/env/requirements-bridge.txt then requirements-bridge-nodeps.txt (--no-deps), the Windows lists with
# onnxruntime in place of onnxruntime-directml. The same steps as release/linux/package/install_env.sh. Log:
# <setup>/install-env.log. LETITEDIT_SETUP_STATUS (set by setup.sh) also gets each step as a protocol line, and
# LETITEDIT_UV_CACHE keeps the downloads there until a build succeeds, so a stopped setup doesn't fetch them again.
set -eu
imports() {
  "$1/bin/python" -I -c "import mcp, numpy, scipy, PIL, pillow_heif, cv2, onnxruntime, fontTools, yaml, soundfile, faster_whisper, kokoro_onnx, huggingface_hub; print('imports OK')"
}
if [ "${1:-}" = --check ]; then imports "$2"; exit; fi
ROOT=${1:?usage: install_env.sh <install folder>}
PYTHON_VERSION=${LETITEDIT_PYTHON_VERSION:-3.14.7}
if [ "$#" = 1 ] && [ -d "$ROOT/.letitedit-versions" ]; then
  exec sh "$ROOT/setup/setup.sh" --root "$ROOT" --repair
fi
SETUP=${2:-"$ROOT/setup"}
if [ -e "$ROOT/env" ] || [ -L "$ROOT/env" ] || [ -e "$ROOT/python" ]; then
  echo 'To repair an installed environment, run: sh <tools folder>/setup/setup.sh --repair' >&2
  exit 1
fi
LOG="$SETUP/install-env.log"
UV="$SETUP/uv/uv"
ENV_DIR="$ROOT/env"
PY="$ENV_DIR/bin/python"
CACHE=${LETITEDIT_UV_CACHE:-"$SETUP/uv-cache"}
export UV_NO_CONFIG=1 UV_CACHE_DIR="$CACHE" UV_PYTHON_INSTALL_DIR="$ROOT/python" \
       UV_PYTHON_BIN_DIR="$ROOT/python/bin" UV_PYTHON_PREFERENCE=only-managed UV_LINK_MODE=copy UV_NO_PROGRESS=1 \
       PYTHONUTF8=1
unset VIRTUAL_ENV PYTHONHOME PYTHONPATH PYTHONDONTWRITEBYTECODE

say() { echo "$1"; printf '[%s] %s\n' "$(date +%FT%T)" "$1" >> "$LOG"; }
step() { say "$1"; [ -z "${LETITEDIT_SETUP_STATUS:-}" ] || echo "letitedit-setup: note $1" >> "$LETITEDIT_SETUP_STATUS"; }
fail() { say "FAILED: $1 (see $LOG)"; exit 1; }
run() {  # run <what> <uv arguments...>
  what=$1; shift
  echo "> uv $*" >> "$LOG"
  "$UV" "$@" >> "$LOG" 2>&1 || fail "$what"
}

mkdir -p "$SETUP"
echo "letitedit environment build $(date +%FT%T) in $ROOT" > "$LOG"
say "letitedit is setting up its Python tools. This needs the internet; about two minutes on a fast connection."
step "Getting Python $PYTHON_VERSION (about 30 MB)"
# uv names the new Python's library with install_name_tool. On a Mac without Apple's developer tools that program is
# only a stand-in that asks the person to install the tools (a dialog in the middle of setup). The tools use ready-made
# packages only, so uv runs here with /usr/bin left off PATH: it skips the renaming with a warning on every Mac alike.
echo "> uv python install $PYTHON_VERSION --no-bin (PATH without /usr/bin)" >> "$LOG"
PATH=/bin:/usr/sbin:/sbin "$UV" python install "$PYTHON_VERSION" --no-bin >> "$LOG" 2>&1 || fail 'Python download'
BASE=
for d in "$ROOT"/python/cpython-"$PYTHON_VERSION"-macos-*; do
  [ ! -L "$d" ] && [ -x "$d/bin/python3" ] && { BASE="$d/bin/python3"; break; }
done
[ -n "$BASE" ] || fail "Python $PYTHON_VERSION did not arrive"
# Python's own venv, named after the exact Python folder (not uv's cpython-3.14-... link, which is removed)
"$BASE" -I -m venv --without-pip "$ENV_DIR" >> "$LOG" 2>&1 || fail "could not make the tool environment"
[ -x "$PY" ] || fail "could not make the tool environment"
for l in "$ROOT"/python/cpython-*; do [ ! -L "$l" ] || rm -f "$l"; done
step "Getting the packages letitedit's tools use (about 200 MB)"
run 'packages' pip install --python "$PY" -r "$SETUP/env/requirements-bridge.txt"
step "Getting two speech packages"
run 'speech packages' pip install --python "$PY" --no-deps -r "$SETUP/env/requirements-bridge-nodeps.txt"
step "Checking (the first start of the tools takes about half a minute)"
"$UV" pip freeze --python "$PY" > "$ENV_DIR/installed-packages.txt" 2>/dev/null
if ! scan=$("$PY" -I "$SETUP/env/licence_scan.py" "$ENV_DIR/licences.tsv" 2>&1); then
  echo "$scan" >> "$LOG"; fail "an AGPL package is in the environment: $scan"
fi
echo "$scan" >> "$LOG"
imports "$ENV_DIR" >> "$LOG" 2>&1 || fail "the tools' packages do not load"
rm -rf "$CACHE"
date +%FT%T > "$ENV_DIR/letitedit-env.ok"
say "Done: the tool environment is ready."
rm -f "$SETUP/setup-problem.json"
exit 0
