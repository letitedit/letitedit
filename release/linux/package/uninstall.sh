#!/bin/sh
# Removes letitedit (Linux) from this user's account, as the Windows uninstaller does.
#
#   sh <install folder>/uninstall.sh [--all] [--yes]
#
# Takes letitedit's entries out of Claude Code's and Codex's settings (only while they still point here) and its
# skills from their skills folders, removes the models and model environments letitedit downloaded or built (only
# those it recorded), the app menu entry, the ~/.local/bin link and the program files listed in the installed
# release's file list. Everything else under the folder stays, at its own path: settings.json, appdata/, Studio jobs,
# projects and files saved anywhere in the folder, and New video runs (beside it, in letitedit-new-video-runs). A check runs first; when something would block the
# removal, nothing is changed and this script stays to run again. --all removes the whole folder and the editor's
# per-user folders.
set -u
ROOT=$(cd "$(dirname "$0")" && pwd -P)
ALL=0 YES=0
for a in "$@"; do
  case "$a" in --all) ALL=1 ;; --yes|-y) YES=1 ;; -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
    *) echo "uninstall: unknown option $a"; exit 64 ;; esac
done
DATA=${XDG_DATA_HOME:-$HOME/.local/share}
[ -f "$ROOT/setup/letitedit-install.json" ] || { echo "$ROOT is not a letitedit install; nothing removed."; exit 1; }
case "$ROOT" in /|"$HOME"|"$HOME/"|"$DATA") echo "refusing to remove $ROOT"; exit 1 ;; esac
if [ "$YES" = 0 ] && [ -t 0 ]; then
  printf 'Remove letitedit from %s%s? [y/N] ' "$ROOT" "$([ $ALL = 1 ] && echo ', including settings and saved Studio jobs')"
  read -r answer
  case "$answer" in y*|Y*) ;; *) echo "Nothing removed."; exit 0 ;; esac
fi
exec 9<"$ROOT"
flock -n 9 || { echo "Another installer is using $ROOT. Try removing letitedit again afterwards."; exit 1; }
# The app menu entry, its icon, the project file type and the ~/.local/bin shortcut live outside the folder. They are
# checked with the program and removed before it, while this script can still run again.
# The options are read; the positional parameters now hold these paths.
set -- "$DATA/applications/letitedit.desktop" "$DATA/icons/hicolor/256x256/apps/letitedit.png"        "$DATA/mime/packages/letitedit-mlt.xml"
[ "$(readlink "$HOME/.local/bin/letitedit" 2>/dev/null)" = "$ROOT/letitedit" ] && set -- "$@" "$HOME/.local/bin/letitedit"
blocked=0
for f in "$@"; do
  if { [ -e "$f" ] || [ -L "$f" ]; } && ! { [ -w "${f%/*}" ] && [ -x "${f%/*}" ]; }; then
    echo "Cannot remove $f: check write permissions on ${f%/*}."
    blocked=1
  fi
done
if [ "$blocked" = 1 ]; then
  echo "Nothing was removed. Fix the problem above and rerun $ROOT/uninstall.sh."
  exit 1
fi
remove_outside() {
  for f in "$@"; do
    rm -f "$f"
    if [ -e "$f" ] || [ -L "$f" ]; then
      echo "Could not remove $f. Fix the problem and rerun $ROOT/uninstall.sh."
      exit 1
    fi
  done
  command -v update-mime-database >/dev/null && update-mime-database "$DATA/mime" >/dev/null 2>&1
  return 0
}
if [ "$ALL" = 0 ]; then
  py="$ROOT/env/bin/python"
  [ -x "$py" ] || py=$(command -v python3)
  if [ -z "$py" ] || ! "$py" -I "$ROOT/setup/activate_version.py" --check-remove-program "$ROOT"; then
    echo "Could not safely remove the program from $ROOT. Fix the problem above and rerun $ROOT/uninstall.sh."
    exit 1
  fi
  # Recorded downloads only (model_fetch's and env_build's records), never a whole working folder.
  "$py" -I "$ROOT/setup/letitedit_setup.py" cleanup || true
  remove_outside "$@"
  if ! "$py" -I "$ROOT/setup/activate_version.py" --remove-program "$ROOT"; then
    echo "Could not safely remove the program from $ROOT. Your working files were kept."
    exit 1
  fi
else
  if [ -x "$ROOT/env/bin/python" ]; then
    "$ROOT/env/bin/python" -I "$ROOT/setup/letitedit_setup.py" cleanup --working-files || true
  fi
  remove_outside "$@"
  # Every direct child, dot names included (.[!.]* and ..?* together cover all but . and ..).
  failed=0
  for f in "$ROOT"/* "$ROOT"/.[!.]* "$ROOT"/..?*; do
    [ -e "$f" ] || [ -L "$f" ] || continue
    rm -rf "$f" || failed=1
    if [ -e "$f" ] || [ -L "$f" ]; then failed=1; fi
  done
  if [ "$failed" = 1 ]; then
    echo "Some files in $ROOT could not be removed (see above). Fix the problem, then remove what is left of $ROOT."
    exit 1
  fi
fi
rmdir "$ROOT" 2>/dev/null
if [ -d "$ROOT" ]; then
  echo "letitedit is removed. Your settings and working files stay in $ROOT."
else
  echo "letitedit is removed."
fi
