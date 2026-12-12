#!/bin/sh
# Double-click to remove letitedit, for when the app is already in the Trash. It asks first; your videos are kept.
sh "$(cd "$(dirname "$0")" && pwd)/uninstall.sh"
code=$?
echo
printf 'Press Return to close this window. '
read -r _
exit "$code"
