#!/usr/bin/env bash
# letitedit's Mac disk image (tests/t486/PLAN.md, step 5): letitedit.app beside a link to Applications, APFS, lzma
# (hdiutil format ULMO), laid out by dmgbuild without Finder. Then the checks on the image as a person gets it.
#
#   BUILD=YYYYMMDD.N release/macos/package/make-dmg.sh
#
# Settings (environment): APP (default /Volumes/letitedit-build/out/letitedit.app: the release build with its
# payload), OUT (default ~/Developer/letitedit-mac/release), VERSION (default 1.0.0-beta-$BUILD), DMGBUILD (a Python
# with dmgbuild 1.6.5; default ~/Developer/letitedit-mac/cache/dmgbuild-venv/bin/python, made with uv if missing).
# Writes $OUT/letitedit-<VERSION>-macos-arm64.dmg and .dmg.sha256. Checks, each must pass:
#   the app's own seal (codesign --verify --deep --strict) before and on the mounted image; no extended attributes
#   but com.apple.provenance (macOS 15 puts it on every file a program started from a downloaded app writes, and no
#   program can remove it: an opaque number from this Mac's own records, nothing personal; a build started from
#   Terminal or a CI runner has none); nothing hidden on the image but the window settings (.DS_Store) and the
#   volume's icon (.VolumeIcon.icns), no .fseventsd or .Trashes;
#   release/installer/check_private.py --public --dir on the mounted image exits 0 (temporary exceptions block too).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
TOOLS=$(cd "$here/../../.." && pwd)
APP=${APP:-/Volumes/letitedit-build/out/letitedit.app}
OUT=${OUT:-$HOME/Developer/letitedit-mac/release}
BUILD=${BUILD:?set BUILD=YYYYMMDD.N}
VERSION=${VERSION:-1.0.0-beta-$BUILD}
VENV=$HOME/Developer/letitedit-mac/cache/dmgbuild-venv
DMGBUILD=${DMGBUILD:-$VENV/bin/python}
export PATH="/usr/bin:/bin:/usr/sbin:/sbin"
NAME=letitedit-$VERSION-macos-arm64
DMG=$OUT/$NAME.dmg
[ -x "$APP/Contents/MacOS/letitedit" ] || { echo "make-dmg: no app at $APP" >&2; exit 1; }
[ -f "$APP/Contents/Resources/payload/setup/letitedit-install.json" ] || { echo "make-dmg: the app has no payload" >&2; exit 1; }
grep -q "\"build\": \"$BUILD\"" "$APP/Contents/Resources/payload/setup/letitedit-install.json" \
  || { echo "make-dmg: the payload is not build $BUILD" >&2; exit 1; }
if [ ! -x "$DMGBUILD" ]; then
  UV_CACHE_DIR=$HOME/Developer/letitedit-mac/cache/uv /opt/homebrew/bin/uv venv -q --python /usr/bin/python3 "$VENV"
  UV_CACHE_DIR=$HOME/Developer/letitedit-mac/cache/uv /opt/homebrew/bin/uv pip install -q --python "$VENV/bin/python" dmgbuild==1.6.5
fi
mkdir -p "$OUT"
xattr -cr "$APP"
codesign --verify --deep --strict "$APP"
rm -f "$DMG" "$DMG.sha256" "$DMG.checked"
t0=$(date +%s)
"$DMGBUILD" -m dmgbuild -s "$here/dmg_settings.py" -D app="$APP" letitedit "$DMG"
t1=$(date +%s)
xattr -c "$DMG"
(cd "$OUT" && shasum -a 256 "$NAME.dmg" > "$NAME.dmg.sha256")

# the image as a person gets it: mounted read-only, hidden from Finder, at a random place
MNT=$(mktemp -d "${TMPDIR:-/tmp}/letitedit-dmg.XXXXXX")
hdiutil attach -quiet -readonly -nobrowse -noautoopen -mountpoint "$MNT" "$DMG"
fail=0
codesign --verify --deep --strict "$MNT/letitedit.app" || { echo "make-dmg: the mounted app's seal is broken" >&2; fail=1; }
[ "$(readlink "$MNT/Applications")" = /Applications ] || { echo "make-dmg: no Applications link" >&2; fail=1; }
hidden=$(cd "$MNT" && ls -A | grep '^\.' | grep -v -x -e '\.DS_Store' -e '\.VolumeIcon\.icns' || true)
[ -z "$hidden" ] || { echo "make-dmg: hidden files on the image: $hidden" >&2; fail=1; }
attrs=$(xattr -r "$MNT/letitedit.app" "$MNT/.VolumeIcon.icns" 2>/dev/null | awk -F': ' '{print $NF}' | sort | uniq -c)
echo "make-dmg: extended attributes on the image: ${attrs:-none}"
echo "$attrs" | grep -v -e '^$' -e ' com\.apple\.provenance$' -e ' com\.apple\.FinderInfo$' >/dev/null \
  && { echo "make-dmg: other extended attributes on the image" >&2; fail=1; }
/usr/bin/python3 -I "$TOOLS/release/installer/check_private.py" --public --dir "$MNT" --json "$OUT/$NAME.check_private.json" \
  > "$OUT/$NAME.check_private.txt" || { echo "make-dmg: the leak check found something: $OUT/$NAME.check_private.txt" >&2; fail=1; }
tail -1 "$OUT/$NAME.check_private.txt"
hdiutil detach -quiet "$MNT" && rmdir "$MNT"
# the record that these checks passed, for make_public_repo.py on a PC that can't read the image
# (release/macos/mac_release_asset.py); never a Release file
rm -f "$DMG.checked"
[ "$fail" = 0 ] && printf 'letitedit-dmg-checked/1\n%s\n%s\n' "$(cat "$DMG.sha256")" \
  "$(tail -1 "$OUT/$NAME.check_private.txt")" > "$DMG.checked"
echo "make-dmg: $DMG, $(stat -f %z "$DMG") bytes, $((t1 - t0)) s; $(cat "$OUT/$NAME.dmg.sha256")"
exit $fail
