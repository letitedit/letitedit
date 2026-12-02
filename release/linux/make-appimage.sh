#!/usr/bin/env bash
# PROTOTYPE, never shipped or published: packs /out/app (stage.sh) as one AppImage of the editor alone, inside the
# build image (run through run-in-container.sh). What a real package still needs is in tests/t390/REPORT.md (T392).
#   -> /out/letitedit-prototype-x86_64.AppImage
# appimagetool (github.com/AppImage/appimagetool, MIT; its "continuous" release, AppImageKit's old numbered releases
# are gone) is downloaded once into /work/cache and run without FUSE (APPIMAGE_EXTRACT_AND_RUN=1); it fetches the
# AppImage runtime (type2-runtime, MIT) itself. Both SHA-256s are printed: a real package (T392) pins them.
set -euo pipefail
TOOL_URL=https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
TOOL=/work/cache/appimagetool-continuous-x86_64.AppImage
APPDIR=/work/appimage/letitedit.AppDir
OUTFILE=/out/letitedit-prototype-x86_64.AppImage
[ -x /out/app/letitedit ] || { echo "make-appimage: no /out/app (run stage.sh)" >&2; exit 1; }
mkdir -p /work/cache
[ -f "$TOOL" ] || curl -fsSL -o "$TOOL" "$TOOL_URL"
chmod +x "$TOOL"
sha256sum "$TOOL"

rm -rf "$APPDIR"
mkdir -p "$(dirname "$APPDIR")"
cp -a /out/app "$APPDIR"
cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
# letitedit prototype AppImage: runs the editor's wrapper inside the mounted image.
HERE=$(dirname "$(readlink -f "$0")")
exec "$HERE/letitedit" "$@"
EOF
chmod 755 "$APPDIR/AppRun"
cp -p /editor/icons/letitedit/letitedit_icon_256.png "$APPDIR/letitedit.png"
cat > "$APPDIR/letitedit.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=letitedit
Comment=AI-assisted video editor (prototype build)
Exec=letitedit %F
Icon=letitedit
Categories=AudioVideo;Video;AudioVideoEditing;
Terminal=false
EOF
APPIMAGE_EXTRACT_AND_RUN=1 ARCH=x86_64 "$TOOL" --no-appstream "$APPDIR" "$OUTFILE"
ls -la "$OUTFILE"
sha256sum "$OUTFILE"
