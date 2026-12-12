#!/bin/sh
# letitedit for macOS: the setup step. Copies the tool files that come inside letitedit.app into the person's tools
# folder (~/Library/Application Support/letitedit), builds the tool server's Python there and switches to them. The
# editor runs it each time it opens; with nothing to do it only checks and exits. No administrator rights.
#
#   sh <letitedit.app>/Contents/Resources/payload/setup/setup.sh [options]
#     --root <folder>   the tools folder (default: $LETITEDIT_ROOT, else ~/Library/Application Support/letitedit)
#     --app <bundle>    the app this payload belongs to (default: the .app that holds this script)
#     --repair          copy the tools and build the Python again even when they look fine
#
# What it does, in order: refuses an app that is on a disk image or runs from a translocated copy; takes the tools
# folder's lock; copies the payload into .letitedit-versions/release.<id> (a copy-on-write clone where the disk can)
# and takes the download mark off that copy; builds or reuses the Python (needs the internet the first time); fits the
# tools to the folder; makes the link <tools folder>/app/letitedit.app; switches to the new release in one step
# (activate_version.py: the previous one is kept, the person's folders are never touched).
#
# For the editor: lines starting "letitedit-setup: " are the protocol, on standard output and, while this run holds the
# lock, in <tools folder>/.letitedit-versions/setup-status. The words after the prefix are: ready, working, pid <n>,
# step <n>/4 <text>, note <text>, done, failed <text>, busy, move <text>. Other lines are detail for a person.
# Exit codes: 0 ready or done, 1 failed, 64 bad options, 75 another setup is working on this folder, 77 the app has to
# be moved to Applications first. Log: <tools folder>/.letitedit-versions/install.log
#
# <tools folder>/setup/setup.sh --repair runs the installed app's copy of this script (through app/letitedit.app).
set -u
# Only the system's own programs (cp -c, mv -h, lockf or perl, xattr): never a person's GNU tools. A test may put stand-ins first.
PATH="${LETITEDIT_SETUP_PATH:+$LETITEDIT_SETUP_PATH:}/usr/bin:/bin:/usr/sbin:/sbin"
export PATH

PREFIX='letitedit-setup:'
STATUS=
tell() { echo "$PREFIX $1"; [ -z "$STATUS" ] || echo "$PREFIX $1" >> "$STATUS"; }

HERE=$(cd "$(dirname "$0")/.." && pwd -P) || exit 1
ROOT=${LETITEDIT_ROOT:-}
APP=
REPAIR=0
while [ $# -gt 0 ]; do
  case "$1" in
    --root) ROOT=${2:?--root needs a folder}; shift ;;
    --app) APP=${2:?--app needs the app}; shift ;;
    --repair) REPAIR=1 ;;
    -h|--help) sed -n '2,24p' "$0"; exit 0 ;;
    *) echo "letitedit setup: unknown option $1 (see --help)"; exit 64 ;;
  esac
  shift
done

# Run from the tools folder itself (setup/setup.sh there): the tools to install are the app's.
if [ -d "$HERE/.letitedit-versions" ] || [ -L "$HERE/.prefix" ]; then
  [ -n "$ROOT" ] || ROOT=$HERE
  [ -L "$HERE/.prefix" ] && ROOT=$(cd "$HERE/.prefix" && pwd -P)
  inside="$ROOT/app/letitedit.app/Contents/Resources/payload/setup/setup.sh"
  if [ ! -f "$inside" ]; then
    tell "failed letitedit.app is not where it was. Put letitedit in Applications and open it."
    exit 1
  fi
  real=$(cd "$ROOT/app/letitedit.app" && pwd -P)
  if [ "$REPAIR" = 1 ]; then
    exec sh "$real/Contents/Resources/payload/setup/setup.sh" --root "$ROOT" --repair
  fi
  exec sh "$real/Contents/Resources/payload/setup/setup.sh" --root "$ROOT"
fi

if [ -z "$APP" ]; then
  case "$HERE" in
    */Contents/Resources/payload) APP=${HERE%/Contents/Resources/payload} ;;
    *) echo "letitedit setup: this script is not inside letitedit.app; name the app with --app."; exit 64 ;;
  esac
fi
APP=$(cd "$APP" 2>/dev/null && pwd -P) || { tell "failed the app folder is missing."; exit 1; }

# An app opened from the disk image or straight from Downloads runs from a place that will vanish: nothing may point
# there. (macOS "translocates" such an app to a random read-only folder.)
read_only_volume() {
  mount_point=$(df -P "$1" 2>/dev/null | sed -n '2s/^.*[0-9]% *//p')
  [ -n "$mount_point" ] && mount | grep -F " on $mount_point (" | grep -q 'read-only'
}
case "$APP/" in
  */AppTranslocation/*) tell "move Move letitedit to your Applications folder, then open it there."; exit 77 ;;
esac
if read_only_volume "$APP"; then
  tell "move Move letitedit to your Applications folder, then open it there."
  exit 77
fi
[ -x "$APP/Contents/MacOS/letitedit" ] && [ -x "$APP/Contents/MacOS/melt" ] || \
  { tell "failed $APP is not a complete letitedit app. Download letitedit again."; exit 1; }

[ -n "$ROOT" ] || ROOT="${HOME:?}/Library/Application Support/letitedit"
case "$ROOT" in /*) ;; *) ROOT="$(pwd)/$ROOT" ;; esac
case "$ROOT" in
  *\'*|*\"*) tell "failed the tools folder's path may not contain quote marks: $ROOT"; exit 1 ;;
esac

MARKER="$HERE/setup/letitedit-install.json"
BUILD=$(sed -n 's/.*"build": *"\([0-9.]*\)".*/\1/p' "$MARKER" 2>/dev/null)
VERSION=$(sed -n 's/.*"version": *"\([^"]*\)".*/\1/p' "$MARKER" 2>/dev/null)
[ -n "$BUILD" ] && [ -n "$VERSION" ] || { tell "failed the app has no build marker. Download letitedit again."; exit 1; }

# The font library for the app's FFmpeg (drawtext by family name): fontconfig reads number-named .conf files there.
FONTS_CONF="${HOME:?}/Library/Caches/letitedit/fonts.d/50-letitedit.conf"
write_fonts_conf() {
  xml=$(printf '%s' "$ROOT/fonts/library" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g')
  want=$(printf '%s\n' '<?xml version="1.0"?>' '<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">' \
                       "<!-- Written by letitedit's setup: the font library of its tools folder. -->" \
                       '<fontconfig>' "  <dir>$xml</dir>" '</fontconfig>')
  [ "$(cat "$FONTS_CONF" 2>/dev/null)" = "$want" ] && return 0
  mkdir -p "${FONTS_CONF%/*}" && printf '%s\n' "$want" > "$FONTS_CONF.new" && mv -f "$FONTS_CONF.new" "$FONTS_CONF"
}

# The link the tool server finds the app's programs through. It lives in the active release and is swapped whole.
point_at_app() {
  link="$ROOT/app/letitedit.app"
  [ "$(readlink "$link" 2>/dev/null)" = "$APP" ] && return 0
  ln -sfn "$APP" "$ROOT/app/.letitedit.app.new" && mv -fh "$ROOT/app/.letitedit.app.new" "$link"
}

up_to_date() {
  [ "$REPAIR" = 0 ] && cmp -s "$MARKER" "$ROOT/setup/letitedit-install.json" && [ -f "$ROOT/env/letitedit-env.ok" ] \
    && [ -x "$ROOT/env/bin/python" ] && [ -f "$ROOT/bridge/letitedit_mcp.py" ] && [ -d "$ROOT/app" ]
}

# Runs "$@" holding the tools folder's lock "$1", or exits 75 at once while another holds it. The kernel drops the
# lock when its holder ends, however it ends. lockf(1) came with macOS 15; macOS 14 has none, so there perl's flock
# (perl is part of macOS 14 and 15) holds the same kind of lock.
hold_lock() {
  lock_file=$1; shift
  if command -v lockf >/dev/null 2>&1; then
    lockf -s -k -t 0 "$lock_file" "$@"
  else
    /usr/bin/perl -MFcntl=:flock -e 'open(my $f, ">>", shift) or exit 71; flock($f, LOCK_EX | LOCK_NB) or exit 75;
      my $c = system { $ARGV[0] } @ARGV; exit($c == -1 ? 127 : ($c & 127) ? 128 + ($c & 127) : $c >> 8)' \
      "$lock_file" "$@"
  fi
}

STORE="$ROOT/.letitedit-versions"
if [ -z "${LETITEDIT_SETUP_LOCKED:-}" ]; then
  if up_to_date; then
    point_at_app || { tell "failed the link to the app could not be written in $ROOT/app."; exit 1; }
    write_fonts_conf || tell "note the font list for the video engine could not be written."
    tell ready
    exit 0
  fi
  mkdir -p "$ROOT" 2>/dev/null || { tell "failed the tools folder could not be made: $ROOT"; exit 1; }
  # The kernel drops the lock when its holder ends, however it ends.
  repair=
  [ "$REPAIR" = 0 ] || repair=--repair
  hold_lock "$ROOT/.setup.lock" env LETITEDIT_SETUP_LOCKED=1 \
    sh "$HERE/setup/setup.sh" --root "$ROOT" --app "$APP" $repair
  code=$?
  [ "$code" != 75 ] || echo "$PREFIX busy"
  exit "$code"
fi
unset LETITEDIT_SETUP_LOCKED

ROOT=$(cd "$ROOT" && pwd -P) || exit 1
STORE="$ROOT/.letitedit-versions"
case "$ROOT" in /|"$HOME"|"$APP"|"$APP"/*) tell "failed $ROOT can't be the tools folder."; exit 1 ;; esac
case "$APP/" in "$ROOT"/*) tell "failed the app can't be inside its own tools folder ($ROOT)."; exit 1 ;; esac
# A folder someone chose must be empty, ours, or hold only what the editor itself writes there before the first setup.
if [ "$ROOT" != "$(cd "$HOME" && pwd -P)/Library/Application Support/letitedit" ] && \
   [ ! -f "$ROOT/setup/letitedit-install.json" ] && [ ! -f "$STORE/install.log" ] && [ ! -f "$ROOT/.letitedit-uninstalled" ]; then
  for entry in "$ROOT"/* "$ROOT"/.[!.]*; do
    [ -e "$entry" ] || [ -L "$entry" ] || continue
    case "${entry##*/}" in
      appdata|cache|envs|instances|jobs|maps|on-demand|studio|new-video-runs|temp|models|chat|settings.json) ;;
      .DS_Store|.setup.lock|.letitedit-versions) ;;
      *) tell "failed $ROOT already holds files that aren't letitedit's; choose another folder."; exit 1 ;;
    esac
  done
fi
[ ! -L "$STORE" ] || { tell "failed the version storage folder is a symbolic link."; exit 1; }
mkdir -p "$STORE" || { tell "failed the tools folder can't be written: $ROOT"; exit 1; }
LOG="$STORE/install.log"
STATUS="$STORE/setup-status"
: > "$STATUS"
say() { echo "$1"; printf '[%s] %s\n' "$(date +%FT%T)" "$1" >> "$LOG"; }
stop() { printf '[%s] FAILED: %s\n' "$(date +%FT%T)" "$1" >> "$LOG"; tell "failed $1"; exit 1; }
tell working
tell "pid $$"
say "Setting up letitedit $VERSION in $ROOT from $APP"

free_kb=$(df -Pk "$ROOT" | awk 'NR==2{print $4}')
[ "${free_kb:-0}" -ge 3145728 ] || stop "letitedit needs 3 GB free on this disk (and more for AI models later); there is $(( ${free_kb:-0} / 1048576 )) GB."

STAGE=
RUNTIME=
cleanup() {
  # A signal just after the switch must never remove the newly active release.
  if [ -n "$STAGE" ] && [ "$(cd "$STORE/current" 2>/dev/null && pwd -P)" != "$STAGE" ]; then
    chmod -R u+w "$STAGE" 2>/dev/null
    rm -rf "$STAGE"
    [ -z "$RUNTIME" ] || rm -rf "$RUNTIME"
  fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP
# What an earlier run that was killed outright left behind: a release that never became active holds no .package-files.
for old in "$STORE"/release.*; do
  [ -d "$old" ] && [ ! -f "$old/.package-files" ] && [ "$(cd "$STORE/current" 2>/dev/null && pwd -P)" != "$old" ] || continue
  runtime_of=$(readlink "$old/env" 2>/dev/null)
  chmod -R u+w "$old" 2>/dev/null
  rm -rf "$old"
  case "$runtime_of" in
    "$STORE"/runtime.*/env) [ -f "${runtime_of%/env}/.package-files" ] || rm -rf "${runtime_of%/env}" ;;
  esac
done
for old in "$STORE"/runtime.*; do
  [ -d "$old" ] && [ ! -f "$old/.package-files" ] && [ ! -f "$old/env/letitedit-env.ok" ] && rm -rf "$old"
done

tell "step 1/4 Copying letitedit's tools"
STAGE=$(mktemp -d "$STORE/release.XXXXXXXX") || stop "the new release folder could not be made."
if ! cp -cRp "$HERE/." "$STAGE/" 2>> "$LOG"; then
  say "A copy-on-write clone wasn't possible; copying the files."
  rm -rf "$STAGE" && mkdir "$STAGE" && cp -Rp "$HERE/." "$STAGE/" 2>> "$LOG" || stop "copying letitedit's tools failed (is the disk full?)."
fi
chmod -R u+w "$STAGE" || stop "the copied tools could not be made writable."
# The copy keeps the app's download mark; macOS would then ask about, or refuse, uv and Node.
xattr -dr com.apple.quarantine "$STAGE" 2>> "$LOG"
for need in setup/uv/uv setup/install_env.sh setup/activate_version.py setup/relocate.py setup/letitedit_setup.py \
            bridge/letitedit_mcp.py uninstall.sh; do
  [ -f "$STAGE/$need" ] || stop "the app's tools are incomplete ($need is missing). Download letitedit again."
done
for own in app env python .prefix .package-files; do
  [ ! -e "$STAGE/$own" ] && [ ! -L "$STAGE/$own" ] || stop "the app's tools must not hold '$own'."
done

tell "step 2/4 Getting the Python letitedit's AI tools use"
want=$(cat "$STAGE/setup/env/requirements-bridge-nodeps.txt" "$STAGE/setup/env/requirements-bridge.txt" | cksum | cut -d' ' -f1) \
  && [ -f "$STAGE/setup/env/requirements-bridge.txt" ] && [ -f "$STAGE/setup/env/requirements-bridge-nodeps.txt" ] \
  || stop "the package lists are missing."
have=$(cat "$ROOT/env/requirements.cksum" 2>/dev/null)
runtime=
if [ "$REPAIR" = 0 ] && [ -f "$ROOT/env/letitedit-env.ok" ] && [ "$want" = "$have" ] && \
   sh "$STAGE/setup/install_env.sh" --check "$ROOT/env" >> "$LOG" 2>&1; then
  runtime=$(dirname "$(readlink -f "$ROOT/env")")
  say "Using the Python that is already there."
else
  RUNTIME=$(mktemp -d "$STORE/runtime.XXXXXXXX") || stop "the new Python folder could not be made."
  LETITEDIT_SETUP_STATUS="$STATUS" LETITEDIT_UV_CACHE="$STORE/uv-cache" \
    sh "$STAGE/setup/install_env.sh" "$RUNTIME" "$STAGE/setup" || {
      cp "$STAGE/setup/install-env.log" "$STORE/last-install-env.log" 2>/dev/null
      stop "Python could not be set up. This needs the internet; check the connection and try again."
    }
  echo "$want" > "$RUNTIME/env/requirements.cksum"
  runtime=$RUNTIME
fi
ln -s "$runtime/env" "$STAGE/env" && ln -s "$runtime/python" "$STAGE/python" || stop "the Python could not be linked."
PY="$STAGE/env/bin/python"

tell "step 3/4 Fitting the tools to this Mac"
ln -s "$ROOT" "$STAGE/.prefix" || stop "the release could not be tied to $ROOT."
mkdir "$STAGE/app" && ln -s "$APP" "$STAGE/app/letitedit.app" || stop "the link to the app could not be made."
# The editor's versioned name, which the tools read the build number from, and which starts the app's editor.
cat > "$STAGE/app/letitedit-$BUILD.sh" <<'EOF'
#!/bin/sh
# Starts the editor of the app this tools folder belongs to.
here=$(cd "$(dirname "$0")" && pwd -P)
root=$(cd "$here/../.prefix" && pwd -P)
export LETITEDIT_ROOT="${LETITEDIT_ROOT:-$root}"
exec "$root/app/letitedit.app/Contents/MacOS/letitedit" "$@"
EOF
chmod 755 "$STAGE/app/letitedit-$BUILD.sh" "$STAGE/uninstall.sh"
[ ! -f "$STAGE/Uninstall letitedit.command" ] || chmod 755 "$STAGE/Uninstall letitedit.command"
"$PY" -I -B "$STAGE/setup/relocate.py" "$STAGE" --install-path "$ROOT" --exe "letitedit-$BUILD.sh" >> "$LOG" 2>&1 \
  || stop "the tools could not be fitted to $ROOT (see $LOG)."

tell "step 4/4 Switching to this version"
if [ -n "$RUNTIME" ]; then
  "$PY" -I -B "$STAGE/setup/activate_version.py" "$ROOT" "$STAGE" "$RUNTIME" 2>> "$LOG" || stop "the new version could not be switched in (see $LOG)."
else
  "$PY" -I -B "$STAGE/setup/activate_version.py" "$ROOT" "$STAGE" 2>> "$LOG" || stop "the new version could not be switched in (see $LOG)."
fi
rm -f "$ROOT/.letitedit-uninstalled"
rm -rf "$STORE/uv-cache"
mkdir -p "$ROOT/cache"                  # the hardware report measures the disk there before anything is cached
write_fonts_conf || tell "note the font list for the video engine could not be written."
# Claude Code and Codex already connected here keep working through the folder; their copies of the skills are renewed.
"$ROOT/env/bin/python" -I "$ROOT/setup/letitedit_setup.py" refresh >> "$LOG" 2>&1 \
  || tell "note the editing skills could not be renewed; connect your AI again from the app."
say "letitedit $VERSION is ready."
tell done
exit 0
