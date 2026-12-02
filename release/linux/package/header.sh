#!/bin/sh
# letitedit for Linux: the installer. Run it as yourself (not with sudo):
#
#     sh letitedit-@VERSION@-linux-x86_64.run [--dir <folder>] [--yes] [--no-ai-setup] [--help]
#
# It unpacks letitedit (a tar.xz archive appended to this script) into a temporary folder in your home folder and
# runs its install.sh, which installs letitedit for you alone. --extract <folder> only unpacks it.
# Contents: @FILES@ files, @BYTES@ bytes unpacked; archive SHA-256 @SHA256@
set -u
self=$0
case "$self" in /*) ;; *) self="$(pwd)/$self" ;; esac
line=$(awk '/^__LETITEDIT_ARCHIVE_BELOW__$/ { print NR + 1; exit }' "$self")
[ -n "$line" ] || { echo "This installer is damaged (no archive in it). Download it again."; exit 1; }
command -v xz >/dev/null || { echo "The xz program is missing (Ubuntu/Debian: sudo apt install xz-utils; Fedora: sudo dnf install xz)."; exit 1; }
if [ "${1:-}" = --extract ]; then
  dest=${2:?usage: --extract <folder>}
  mkdir -p "$dest" && tail -n +"$line" "$self" | xz -dc | tar -xf - -C "$dest" && echo "Unpacked into $dest/letitedit"
  exit $?
fi
if [ "$(id -u)" = 0 ] && [ -z "${LETITEDIT_ALLOW_ROOT:-}" ]; then
  echo "Run this as yourself, not as root or with sudo: letitedit installs into your own folder."; exit 1
fi
base=${XDG_CACHE_HOME:-$HOME/.cache}
mkdir -p "$base" || exit 1
tmp=$(mktemp -d "$base/letitedit-install.XXXXXX") || exit 1
trap 'rm -rf "$tmp"' EXIT
trap 'exit 130' INT TERM
echo "Unpacking letitedit..."
if ! tail -n +"$line" "$self" | xz -dc | tar -xf - -C "$tmp"; then
  echo "Unpacking failed: the download may be incomplete, or the disk full. Download it again and retry."; exit 1
fi
sh "$tmp/letitedit/install.sh" "$@"
exit $?
__LETITEDIT_ARCHIVE_BELOW__
