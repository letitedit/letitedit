#!/bin/sh
# Removes letitedit (macOS) from this person's account, as the Windows uninstaller does. No administrator rights.
#
#   sh "<tools folder>/uninstall.sh" [options]
#     --all           also remove letitedit's settings, appdata, Studio jobs and everything else in the tools folder
#     --yes           don't ask
#     --keep-app      leave letitedit.app where it is
#     --wait-pid <n>  first wait for that process to end (the editor, when it started this)
#
# Takes letitedit's entries out of Claude Code's and Codex's settings (only while they still point here) and its
# skills from their skills folders, removes the models and model environments letitedit downloaded or built (only
# those it recorded), the program files listed in the installed release's file list, the font list it gave the video
# engine and its caches (~/Library/Caches/letitedit), the editor's playback copies and previews, the tools folder's
# cache/, instances/ and temp/, then moves letitedit.app to the Trash. Everything else in the tools folder stays, at its own path: settings.json, appdata/,
# Studio jobs and files saved there, and New video runs (beside the tools folder, in letitedit-new-video-runs).
# The person's work (~/Movies/letitedit: videos, My Looks, My assets) is never touched, --all included. A check runs first; when something
# would block the removal, nothing is changed and this script stays to run again.
set -u
PATH="${LETITEDIT_SETUP_PATH:+$LETITEDIT_SETUP_PATH:}/usr/bin:/bin:/usr/sbin:/sbin"
export PATH
HERE=$(cd "$(dirname "$0")" && pwd -P)
ROOT=$HERE
# Run from a release folder itself: the tools folder is the one that holds the releases.
case "$HERE" in */.letitedit-versions/release.*) ROOT=${HERE%/.letitedit-versions/release.*} ;; esac
ALL=0 YES=0 KEEP_APP=0 WAIT=
args=
while [ $# -gt 0 ]; do
  case "$1" in
    --all) ALL=1 ;;
    --yes|-y) YES=1 ;;
    --keep-app) KEEP_APP=1 ;;
    --wait-pid) WAIT=${2:?--wait-pid needs a number}; shift ;;
    -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
    *) echo "uninstall: unknown option $1"; exit 64 ;;
  esac
  shift
done
[ -f "$ROOT/setup/letitedit-install.json" ] || { echo "$ROOT is not a letitedit install; nothing removed."; exit 1; }
case "$ROOT" in /|"${HOME:?}"|"$HOME/"|"$HOME/Library"|"$HOME/Library/Application Support")
  echo "refusing to remove $ROOT"; exit 1 ;;
esac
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
if [ -z "${LETITEDIT_SETUP_LOCKED:-}" ]; then
  if [ "$YES" = 0 ] && [ -t 0 ]; then
    printf 'Remove letitedit from this Mac%s? [y/N] ' "$([ $ALL = 1 ] && echo ', including its settings and saved Studio jobs')"
    read -r answer
    case "$answer" in y*|Y*) ;; *) echo "Nothing removed."; exit 0 ;; esac
  fi
  if [ -n "$WAIT" ]; then
    tries=0
    while kill -0 "$WAIT" 2>/dev/null; do
      tries=$((tries + 1))
      [ "$tries" -le 240 ] || { echo "letitedit is still open. Quit it and try again; nothing was removed."; exit 1; }
      sleep 0.5
    done
  fi
  set -- --yes
  [ "$ALL" = 0 ] || set -- "$@" --all
  [ "$KEEP_APP" = 0 ] || set -- "$@" --keep-app
  hold_lock "$ROOT/.setup.lock" env LETITEDIT_SETUP_LOCKED=1 sh "$HERE/uninstall.sh" "$@"
  code=$?
  [ "$code" != 75 ] || echo "letitedit is being set up right now. Try removing it again afterwards."
  exit "$code"
fi
unset LETITEDIT_SETUP_LOCKED

# The app, while the link to it is still there. Only a letitedit app is ever moved.
app=
if [ "$KEEP_APP" = 0 ] && [ -d "$ROOT/app/letitedit.app/Contents/Resources/payload" ]; then
  app=$(cd "$ROOT/app/letitedit.app" && pwd -P)
  id=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$app/Contents/Info.plist" 2>/dev/null)
  [ "$id" = app.letitedit.letitedit ] || app=
fi

# Its own Python; never the system's python3, which on a Mac without developer tools only asks to install them.
py="$ROOT/env/bin/python"
if [ ! -x "$py" ]; then
  py=
  for candidate in "$ROOT"/.letitedit-versions/runtime.*/env/bin/python; do
    [ -x "$candidate" ] && py=$candidate
  done
fi
if [ -z "$py" ]; then
  echo "letitedit's Python is missing, so it can't be removed safely. Open letitedit once (it repairs itself), then try again."
  exit 1
fi

# The font list and the caches live outside the folder; both can be made again.
remove_outside() {
  conf="$HOME/Library/Caches/letitedit/fonts.d/50-letitedit.conf"
  if [ -f "$conf" ] && grep -qF "$(printf '%s' "$ROOT/fonts/library" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g')" "$conf"; then
    rm -f "$conf"
  fi
  rm -rf "$HOME/Library/Caches/letitedit" 2>/dev/null || echo "Some of letitedit's caches could not be removed: $HOME/Library/Caches/letitedit"
  # The editor's playback copies and previews (in LOCALAPPDATA/letitedit, as the Windows uninstaller removes them).
  local_data="${LOCALAPPDATA:-$HOME/Library/Application Support}/letitedit"
  for f in playback-copies playback-previews; do
    rm -rf "${local_data:?}/$f" 2>/dev/null || echo "Some of letitedit's playback copies could not be removed: $local_data/$f"
  done
}

if [ "$ALL" = 0 ]; then
  if ! "$py" -I -B "$ROOT/setup/activate_version.py" --check-remove-program "$ROOT"; then
    echo "Could not safely remove the program from $ROOT. Fix the problem above and try again; nothing was removed."
    exit 1
  fi
  # Recorded downloads only (model_fetch's and env_build's records), never a whole working folder.
  "$py" -I -B "$ROOT/setup/letitedit_setup.py" cleanup || true
  remove_outside
  if ! "$py" -I -B "$ROOT/setup/activate_version.py" --remove-program "$ROOT"; then
    echo "Could not safely remove the program from $ROOT. Your working files were kept."
    exit 1
  fi
  # What the tools make while they run, as the Windows uninstaller removes it: caches (export chunks, frames, motion
  # previews), window records and temporary files. All can be made again.
  for f in cache instances temp; do
    rm -rf "${ROOT:?}/$f" 2>/dev/null || echo "Some of letitedit's files could not be removed: $ROOT/$f"
  done
else
  "$py" -I -B "$ROOT/setup/letitedit_setup.py" cleanup --working-files || true
  remove_outside
  # Every direct child, dot names included (.[!.]* and ..?* together cover all but . and ..).
  failed=0
  for f in "$ROOT"/* "$ROOT"/.[!.]* "$ROOT"/..?*; do
    [ -e "$f" ] || [ -L "$f" ] || continue
    chmod -R u+w "$f" 2>/dev/null
    rm -rf "$f" || failed=1
    if [ -e "$f" ] || [ -L "$f" ]; then failed=1; fi
  done
  if [ "$failed" = 1 ]; then
    echo "Some files in $ROOT could not be removed (see above). Fix the problem, then remove what is left of $ROOT."
    exit 1
  fi
fi

if [ -n "$app" ]; then
  if [ -n "${LETITEDIT_TRASH:-}" ]; then          # a test's own Trash folder
    mv "$app" "$LETITEDIT_TRASH/" 2>/dev/null
  else
    /usr/bin/trash "$app" 2>/dev/null || mv "$app" "$HOME/.Trash/letitedit $(date +%Y%m%d-%H%M%S).app" 2>/dev/null
  fi
  if [ -e "$app" ]; then
    echo "letitedit.app could not be moved to the Trash: drag it there yourself ($app)."
  else
    echo "letitedit.app is in the Trash."
  fi
fi
# An ordinary removal leaves the lock file behind; with nothing else left the folder goes too.
rm -f "$ROOT/.setup.lock"
rmdir "$ROOT/.letitedit-versions" "$ROOT" 2>/dev/null
if [ -d "$ROOT" ]; then
  echo "letitedit is removed. Your settings and working files stay in $ROOT."
else
  echo "letitedit is removed."
fi
exit 0
