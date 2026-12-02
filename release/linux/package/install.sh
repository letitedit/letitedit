#!/bin/sh
# letitedit for Linux: installs letitedit for this user (no administrator rights; nothing outside the home folder).
# The downloaded letitedit-<version>-linux-x86_64.run unpacks itself and runs this; it can also be run from an
# unpacked copy:  sh install.sh [options]
#
#   --dir <folder>     install there (default: $XDG_DATA_HOME/letitedit, normally ~/.local/share/letitedit)
#   --yes              answer yes to the questions (connect Claude Code / Codex)
#   --no-ai-setup      don't connect letitedit to Claude Code or Codex now (later: <folder>/letitedit-setup)
#   --repair           rebuild the Python tools even when they look fine
#   --skip-lib-check   install even when system libraries are missing (the editor may not start)
#
# What it does, in order (the Windows installer's steps): checks this computer (64-bit Intel/AMD, glibc 2.35 or
# newer, the system libraries the editor needs, 4 GB free); copies letitedit into the folder (an update keeps the
# person's settings, models, model environments and projects' working files); builds the tool server's Python in
# the folder (needs the internet, a few minutes); fits the tools to the folder; adds letitedit to the app menu and
# ~/.local/bin; and, when asked, connects letitedit to the person's own Claude Code and Codex (their config files
# get an entry; the editing skills are copied into their skills folders). Log: <folder>/setup/install.log
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
DATA=${XDG_DATA_HOME:-$HOME/.local/share}
ROOT="$DATA/letitedit"
YES=0 AI=ask REPAIR=0 LIBCHECK=1
while [ $# -gt 0 ]; do
  case "$1" in
    --dir) ROOT=$2; shift ;;
    --dir=*) ROOT=${1#--dir=} ;;
    --yes|-y) YES=1 ;;
    --no-ai-setup) AI=no ;;
    --repair) REPAIR=1 ;;
    --skip-lib-check) LIBCHECK=0 ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "letitedit install: unknown option $1 (see --help)"; exit 64 ;;
  esac
  shift
done
case "$ROOT" in /*) ;; *) ROOT="$(pwd)/$ROOT" ;; esac
# The installed environment helper can repair from the checked local copy.
installed_copy=0
if [ -f "$ROOT/.letitedit-versions/current/setup/install.sh" ] && \
   [ "$(readlink -f "$0")" = "$(readlink -f "$ROOT/.letitedit-versions/current/setup/install.sh")" ]; then
  HERE="$ROOT/.letitedit-versions/current"
  installed_copy=1
fi
BUILD=$(sed -n 's/.*"build": *"\([0-9.]*\)".*/\1/p' "$HERE/setup/letitedit-install.json")
VERSION=$(sed -n 's/.*"version": *"\([^"]*\)".*/\1/p' "$HERE/setup/letitedit-install.json")

say() { echo "$1"; [ -n "${LOG:-}" ] && printf '[%s] %s\n' "$(date +%FT%T)" "$1" >> "$LOG"; }
stop() { echo; echo "letitedit was not installed: $1"; exit 1; }

echo "letitedit $VERSION for Linux"
# 1. this computer
[ "$(uname -m)" = x86_64 ] || stop "letitedit for Linux needs a 64-bit Intel or AMD processor (this is $(uname -m))."
if [ "$(id -u)" = 0 ] && [ -z "${LETITEDIT_ALLOW_ROOT:-}" ]; then
  stop "run this as yourself, not as root or with sudo: letitedit installs into your own folder."
fi
glibc=$(getconf GNU_LIBC_VERSION 2>/dev/null | awk '{print $2}')
case "$glibc" in
  2.[0-9]|2.[0-2][0-9]|2.3[0-4]|"") stop "letitedit needs glibc 2.35 or newer (Ubuntu 22.04, Debian 12, Fedora 36 or later); this system has ${glibc:-an unknown C library}." ;;
esac
command -v tar >/dev/null || stop "the tar program is missing."
if [ "$LIBCHECK" = 1 ]; then
  missing=$(sh "$HERE/setup/check_libraries.sh" "$HERE/app") || true
  if [ -n "$missing" ]; then
    echo
    echo "This computer lacks some system libraries the editor needs:"
    echo "$missing" | sed -n 's/^lib: /  /p'
    hint=$(echo "$missing" | sed -n 's/^install: //p')
    [ -n "$hint" ] && { echo "Install them with:"; echo "  $hint"; }
    echo "then run this installer again (or add --skip-lib-check to install anyway)."
    exit 2
  fi
fi
mkdir -p "$ROOT" 2>/dev/null || stop "can't make the folder $ROOT."
free_kb=$(df -Pk "$ROOT" | awk 'NR==2{print $4}')
[ "${free_kb:-0}" -ge 4194304 ] || stop "letitedit needs 4 GB free in $ROOT (and more for models later); there is $((free_kb / 1048576)) GB."
# Lock the prefix directory itself. The kernel releases the lock even after SIGKILL.
exec 9<"$ROOT"
flock -n 9 || stop "another installer is using $ROOT."
ROOT=$(cd "$ROOT" && pwd -P)
STORE="$ROOT/.letitedit-versions"
if [ -n "$(ls -A "$ROOT")" ] && [ ! -f "$ROOT/setup/letitedit-install.json" ] && [ ! -f "$STORE/install.log" ] && \
   [ ! -f "$ROOT/.letitedit-uninstalled" ]; then
  stop "$ROOT already holds files that aren't a letitedit install; choose another folder with --dir."
fi
set -e
[ -n "$BUILD" ] && [ -n "$VERSION" ] || stop "the package has no build or version marker."
[ "$installed_copy" = 0 ] || [ -s "$HERE/.package-files" ] || \
  stop "the installed file list is missing. Run a fresh .run installer with --dir \"$ROOT\" --repair. The old release will be kept for recovery."
[ ! -L "$STORE" ] || stop "the version storage folder is a symbolic link."
mkdir -p "$STORE"
LOG="$STORE/install.log"
say "Preparing letitedit $VERSION in $ROOT..."
STAGE=$(mktemp -d "$STORE/release.XXXXXXXX")
RUNTIME= desktop= icon= mime=
cleanup() {
  rm -f -- "$desktop" "$icon" "$mime"
  # A signal just after the atomic rename must never remove the newly active release.
  if [ "$(readlink -f "$STORE/current")" != "$STAGE" ]; then
    rm -rf "$STAGE"
    [ -z "$RUNTIME" ] || rm -rf "$RUNTIME"
  fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP
if [ "$installed_copy" = 1 ]; then
  # The active release may also contain user files carried by an update. Restage only its package files.
  (cd "$HERE" && xargs -0 -r cp -a --parents -t "$STAGE" -- < .package-files) || stop "copying the installed program failed."
  rm -f "$STAGE/setup/install.log"
else
  cp -a "$HERE/." "$STAGE/" || stop "copying the program failed (is the disk full?)."
  mv "$STAGE/install.sh" "$STAGE/setup/install.sh"
fi
# Read both files successfully before accepting an existing environment.
cat "$STAGE/setup/env/requirements-bridge-nodeps.txt" "$STAGE/setup/env/requirements-bridge.txt" > "$STAGE/.requirements"
want=$(cksum < "$STAGE/.requirements" | cut -d' ' -f1)
rm "$STAGE/.requirements"
have=$(cat "$ROOT/env/requirements.cksum" 2>/dev/null || true)
if [ "$REPAIR" = 1 ] || [ ! -f "$ROOT/env/letitedit-env.ok" ] || [ "$want" != "$have" ]; then
  RUNTIME=$(mktemp -d "$STORE/runtime.XXXXXXXX")
  sh "$STAGE/setup/install_env.sh" "$RUNTIME" "$STAGE/setup" || {
    cp "$STAGE/setup/install-env.log" "$STORE/last-install-env.log" || true
    stop "Python setup failed. See $STORE/last-install-env.log and retry with --repair."
  }
  echo "$want" > "$RUNTIME/env/requirements.cksum"
  runtime=$RUNTIME
else
  runtime=$(dirname "$(readlink -f "$ROOT/env")")
  sh "$STAGE/setup/install_env.sh" --check "$ROOT/env" >> "$LOG" 2>&1 || stop "the existing Python tools failed their import check. Run the installer with --repair (see $LOG)."
  say "Using the existing Python tools."
fi
ln -s "$runtime/env" "$STAGE/env"
ln -s "$runtime/python" "$STAGE/python"
PY="$STAGE/env/bin/python"
"$PY" -I "$STAGE/setup/relocate.py" "$STAGE" --install-path "$ROOT" --exe "letitedit-$BUILD.sh" >> "$LOG" 2>&1 \
  || stop "the tools could not be fitted to $ROOT (see $LOG)."
[ -x "$STAGE/app/letitedit-$BUILD.sh" ] || stop "the versioned editor launcher is missing."
ln -s "$ROOT" "$STAGE/.prefix"
# Tools can start app/letitedit or its versioned link directly, bypassing the desktop launcher.
if [ "$installed_copy" = 0 ]; then
  mv "$STAGE/app/letitedit" "$STAGE/app/.letitedit-launch"
  cat > "$STAGE/app/letitedit" <<'EOF'
#!/bin/sh
app=$(dirname "$(readlink -f "$0")")
export LETITEDIT_ROOT=${LETITEDIT_ROOT:-"$(readlink -f "$app/../.prefix")"}
exec "$app/.letitedit-launch" "$@"
EOF
  chmod 755 "$STAGE/app/letitedit"
fi
cat > "$STAGE/letitedit" <<'EOF'
#!/bin/sh
release=$(dirname "$(readlink -f "$0")")
prefix=$(readlink -f "$release/.prefix")
exec "$release/app/letitedit" --noupgrade --appdata "$prefix/appdata" "$@"
EOF
cat > "$STAGE/letitedit-setup" <<'EOF'
#!/bin/sh
release=$(dirname "$(readlink -f "$0")")
prefix=$(readlink -f "$release/.prefix")
exec "$prefix/env/bin/python" -I "$prefix/setup/letitedit_setup.py" register "$@"
EOF
chmod 755 "$STAGE/letitedit" "$STAGE/letitedit-setup" "$STAGE/uninstall.sh"
# --skip-lib-check permits a first install on a machine still missing libraries. An update must start.
if [ "$LIBCHECK" = 1 ] || [ -f "$ROOT/setup/letitedit-install.json" ]; then
  QT_QPA_PLATFORM=offscreen timeout 30 "$STAGE/letitedit" --version >> "$LOG" 2>&1 || stop "the replacement editor could not start (see $LOG)."
fi
mkdir -p "$DATA/applications" "$DATA/icons/hicolor/256x256/apps" "$DATA/mime/packages" "$HOME/.local/bin"
# Write replacements beside their destinations so a failed copy leaves the old menu usable.
desktop=$(mktemp "$DATA/applications/.letitedit.XXXXXXXX")
"$PY" -I -c 'import pathlib,sys; print(pathlib.Path(sys.argv[1]).read_text().replace("@ROOT@", sys.argv[2]), end="")' "$STAGE/setup/letitedit.desktop" "$ROOT" > "$desktop"
chmod 644 "$desktop"
icon=$(mktemp "$DATA/icons/hicolor/256x256/apps/.letitedit.XXXXXXXX")
cp -p "$STAGE/setup/letitedit.png" "$icon"
mime=$(mktemp "$DATA/mime/packages/.letitedit.XXXXXXXX")
cat > "$mime" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">
  <mime-type type="application/x-letitedit-mlt">
    <comment>letitedit project</comment>
    <glob pattern="*.mlt"/>
  </mime-type>
</mime-info>
EOF
chmod 644 "$mime"
if [ -n "$RUNTIME" ]; then
  "$PY" -I "$STAGE/setup/activate_version.py" "$ROOT" "$STAGE" "$RUNTIME"
else
  "$PY" -I "$STAGE/setup/activate_version.py" "$ROOT" "$STAGE"
fi
PY="$ROOT/env/bin/python"
# The program is active. Each desktop entry can now be published as a whole file.
rm -f "$ROOT/.letitedit-uninstalled"
mv -fT "$desktop" "$DATA/applications/letitedit.desktop" || say "Could not update the app menu. Start $ROOT/letitedit."
mv -fT "$icon" "$DATA/icons/hicolor/256x256/apps/letitedit.png" || say "Could not update the app icon."
mv -fT "$mime" "$DATA/mime/packages/letitedit-mlt.xml" || say "Could not update the project file association."
command -v update-mime-database >/dev/null && update-mime-database "$DATA/mime" >/dev/null 2>&1 || true
command -v update-desktop-database >/dev/null && update-desktop-database "$DATA/applications" >/dev/null 2>&1 || true
link="$HOME/.local/bin/letitedit"
if [ ! -e "$link" ]; then
  ln -sf "$ROOT/letitedit" "$link" || say "Could not add the $link shortcut."
fi
# Optional AI registration can be retried from letitedit-setup.
set +e

# 6. Claude Code and Codex
if [ "$AI" = ask ]; then
  found=$("$PY" -I "$ROOT/setup/letitedit_setup.py" detect 2>/dev/null | "$PY" -I -c "import json,sys; d=json.load(sys.stdin); print(' and '.join(v['name'] for v in d.values() if v['found']))")
  if [ -z "$found" ]; then
    say "Neither Claude Code nor Codex is on this computer. Install one, then run $ROOT/letitedit-setup to connect it."
    AI=no
  elif [ "$YES" = 1 ]; then
    AI=yes
  elif [ -t 0 ]; then
    printf 'Connect letitedit to %s now? Their settings get a "letitedit" entry and the editing skills. [Y/n] ' "$found"
    read -r answer
    case "$answer" in n*|N*) AI=no ;; *) AI=yes ;; esac
  else
    say "Found $found. To connect letitedit to it, run $ROOT/letitedit-setup."
    AI=no
  fi
fi
if [ "$AI" = yes ]; then
  "$PY" -I "$ROOT/setup/letitedit_setup.py" register > "$ROOT/setup/register.json" 2>> "$LOG"
  "$PY" -I -c "
import json, sys
d = json.load(open(sys.argv[1]))
for key, name in (('claude', 'Claude Code'), ('codex', 'Codex')):
    r = d.get(key) or {}
    if 'error' in r: print(f'  {name}: not connected ({r[\"error\"]})')
    elif 'skipped' in r: print(f'  {name}: not on this computer')
    else: print(f'  {name}: connected ({r.get(\"config\")})')
" "$ROOT/setup/register.json" | tee -a "$LOG"
fi

echo
say "letitedit is installed. Start it from your app menu, or run: letitedit"
case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) echo "(~/.local/bin isn't on your PATH yet: log out and in, or run $ROOT/letitedit)";; esac
echo "The AI models download the first time a feature needs them. To remove letitedit: $ROOT/uninstall.sh"
exit 0
