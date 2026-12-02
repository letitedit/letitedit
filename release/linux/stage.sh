#!/usr/bin/env bash
# Lays out /out/app (on the build host: $HOME/letitedit-build/out/app) from the engine prefix and the editor
# build, inside the build image (run through run-in-container.sh). The layout is release/linux/LAYOUT.md's; it follows
# upstream Shotcut's Linux folder (Shotcut.app: wrapper scripts on top, bin/, lib/, share/) with the editor named
# letitedit. Replaces /out/app as a whole (a fresh folder each time, swapped in at the end).
set -euo pipefail
PREFIX=/work/engine/Shotcut/Shotcut.app
BUILD=/work/build-editor
EDITOR=/editor
DEST=/out/app
NEW=/out/app.new
[ -x "$BUILD/src/shotcut" ] || { echo "stage: no editor build at $BUILD (run build-editor.sh)" >&2; exit 1; }
[ ! -e /work/engine/build-in-progress ] || { echo "stage: finish the engine build before staging" >&2; exit 1; }
python3 /tools/release/linux/source_inventory.py --check-engine "$PREFIX" /work/engine/SOURCES.txt /work/engine/src/FFmpeg
rm -rf "$NEW"
mkdir -p "$NEW"/{bin,lib/qt6,lib/qml,share/shotcut}

# The engine and its programs (upstream's prefix: bin/, lib/ with mlt-7, frei0r-1, ladspa; share/ with mlt-7, movit,
# vmaf). Headers, pkg-config files, static libraries and documentation are left out.
cp -a "$PREFIX"/bin/. "$NEW"/bin/
cp -a "$PREFIX"/lib/. "$NEW"/lib/
cp -a "$PREFIX"/share/. "$NEW"/share/
rm -rf "$NEW"/lib/pkgconfig "$NEW"/lib/cmake "$NEW"/share/doc "$NEW"/share/man "$NEW"/share/aclocal
find "$NEW"/lib -name '*.a' -delete -o -name '*.la' -delete
rm -f "$NEW"/bin/*-config
# The base system's own libraries stay the system's: the engine build copies libsystemd (with libcap, libgcrypt and
# liblzma) and libdbus into its prefix, but every Linux desktop has them, and an older copy in front of them breaks the
# system's programs that are started with our library folder set (Ubuntu 26.04's core utilities need a newer libsystemd).
rm -f "$NEW"/lib/lib{systemd,cap,gcrypt,gpg-error,lzma,dbus-1}.so*

# The editor, stripped like Windows' build.ps1 does, and its run-time files (QML views, filters, elements, translations)
strip -o "$NEW"/bin/letitedit "$BUILD"/src/shotcut
cp -a "$EDITOR"/src/qml "$NEW"/share/shotcut/qml
[ -d "$EDITOR"/elements ] && cp -a "$EDITOR"/elements "$NEW"/share/shotcut/elements
mkdir -p "$NEW"/share/shotcut/translations
cp -p "$BUILD"/translations/*.qm "$NEW"/share/shotcut/translations/ 2>/dev/null || true
cp -p "$QTDIR"/translations/qt_*.qm "$QTDIR"/translations/qtbase_*.qm "$NEW"/share/shotcut/translations/
[ -f "$BUILD"/MinimalMediaBackend/libminimalmediaplugin.so ] && mkdir -p "$NEW"/lib/qt6/multimedia \
  && cp -p "$BUILD"/MinimalMediaBackend/libminimalmediaplugin.so "$NEW"/lib/qt6/multimedia/
cp -p "$EDITOR"/COPYING "$NEW"/COPYING

# Qt, as upstream's install_shotcut_linux copies it (the libraries that exist in this Qt; plugins; QML modules)
for m in Charts Concurrent Core DBus Gui LabsFolderListModel Multimedia MultimediaQuick Network OpenGL OpenGLWidgets \
         Qml QmlMeta QmlModels QmlWorkerScript Quick QuickDialogs2 QuickDialogs2QuickImpl QuickDialogs2Utils \
         QuickLayouts QuickShapes QuickTemplates2 QuickWidgets Sql Svg SvgWidgets UiTools WaylandClient \
         WaylandEglClientHwIntegration WebSockets Widgets Xml XcbQpa EglFSDeviceIntegration EglFsKmsSupport \
         EglFsKmsGbmSupport; do
  for f in "$QTDIR"/lib/libQt6$m.so.6*; do [ -e "$f" ] && cp -a "$f" "$NEW"/lib/; done
done
cp -a "$QTDIR"/lib/libQt6QuickControls2*.so.6* "$NEW"/lib/
cp -a "$QTDIR"/lib/lib{icudata,icui18n,icuuc}.so* "$NEW"/lib/
for p in egldeviceintegrations generic iconengines imageformats multimedia platforminputcontexts platforms \
         platformthemes tls wayland-decoration-client wayland-graphics-integration-client wayland-shell-integration \
         xcbglintegrations; do
  [ -d "$QTDIR/plugins/$p" ] && cp -a "$QTDIR/plugins/$p" "$NEW"/lib/qt6/
done
mkdir -p "$NEW"/lib/qt6/sqldrivers && cp -p "$QTDIR"/plugins/sqldrivers/libqsqlite.so "$NEW"/lib/qt6/sqldrivers/
for q in Qt QtCore QtMultimedia QtQml QtQuick; do cp -a "$QTDIR/qml/$q" "$NEW"/lib/qml/; done
printf '[Paths]\nPrefix = ..\nPlugins = lib/qt6\nQml2Imports = lib/qml\nTranslations = share/shotcut/translations\n' \
  > "$NEW"/bin/qt.conf

# Libraries the editor needs that a desktop may lack (T392: ldd on clean Ubuntu 22.04, 24.04 and Fedora 41 images):
# the editor's own logger, Qt 6's X11 helpers (libxcb-cursor and the xcb-util family), VA-API for FFmpeg, and
# the text libraries used by FFmpeg. The rest (OpenGL, X11, libxcb, GLib, ALSA, cairo, DRM, GBM, Wayland, D-Bus,
# systemd, liblzma) comes with every desktop and stays the system's; the package's install.sh checks for it
# (release/linux/package/check_libraries.sh). Qt's FFmpeg media plugin is left out: its FFmpeg 7 isn't shipped (fix 2
# in tests/t390/REPORT.md) and the editor uses Qt's minimal backend on Linux (QT_MEDIA_BACKEND=minimal, main.cpp).
cp -a "$BUILD"/CuteLogger/libCuteLogger.so* "$NEW"/lib/
for l in libxcb-cursor.so.0 libxcb-icccm.so.4 libxcb-image.so.0 libxcb-keysyms.so.1 libxcb-render-util.so.0 \
         libxcb-util.so.1 libxcb-shape.so.0 libxcb-sync.so.1 libxcb-xfixes.so.0 libxcb-xkb.so.1 libxkbcommon-x11.so.0 \
         libva.so.2 libva-drm.so.2 libva-x11.so.2 \
         libass.so.9 libfreetype.so.6 libfontconfig.so.1 libfribidi.so.0 libharfbuzz.so.0; do
  f=$(ldconfig -p | awk -v l="$l" '$1 == l && /x86-64/ && !found {print $NF; found = 1}')   # no early exit: pipefail
  [ -n "$f" ] || { echo "stage: $l is not in the build image" >&2; exit 1; }
  cp -L "$f" "$NEW/lib/$l"
done
notices="$NEW/share/licences/ffmpeg-text"
mkdir -p "$notices"
for pkg in libass9 libfreetype6 libfontconfig1 libfribidi0 libharfbuzz0b; do
  cp -L "/usr/share/doc/$pkg/copyright" "$notices/$pkg.txt"
  dpkg-query -W -f='${binary:Package}\t${Version}\t${source:Package}\t${source:Version}\n' "$pkg"
done > "$notices/packages.tsv"
rm -f "$NEW"/lib/qt6/multimedia/libffmpegmediaplugin.so

# letitedit's font library for fontconfig, sourced by the letitedit and melt wrappers (release/linux/LAYOUT.md, "Fonts").
# On Linux, Qt draws a variable font (Inter, ...) loaded with QFontDatabase::addApplicationFont (what the font-folders
# patch and the editor do with LETITEDIT_FONT_DIRS) at one fixed weight whatever is asked; the same files seen through
# fontconfig give every weight. So the folders in LETITEDIT_FONT_DIRS also go into a small fontconfig file that includes
# the system's, cached under ~/.cache/letitedit, and FONTCONFIG_FILE names it. The patch's own loading is unchanged.
mkdir -p "$NEW"/lib/letitedit
cat > "$NEW"/lib/letitedit/fontconfig.sh <<'EOF'
# sourced by app/letitedit and app/melt (stage.sh); POSIX sh
if [ -n "${LETITEDIT_FONT_DIRS:-}" ] && [ "${LETITEDIT_FONTCONFIG_DIRS:-}" != "$LETITEDIT_FONT_DIRS" ]; then
  _le_dir="${XDG_CACHE_HOME:-${HOME:-/tmp}/.cache}/letitedit"
  _le_key=$(printf '%s|%s' "$LETITEDIT_FONT_DIRS" "${FONTCONFIG_FILE:-}" | md5sum | cut -c1-16)
  _le_conf="$_le_dir/fonts-$_le_key.conf"
  if [ ! -f "$_le_conf" ] && mkdir -p "$_le_dir"; then
    _le_xml() { printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'; }
    {
      echo '<?xml version="1.0"?>'
      echo '<!DOCTYPE fontconfig SYSTEM "fonts.dtd">'
      echo '<fontconfig>'
      echo "  <include ignore_missing=\"yes\">$(_le_xml "${FONTCONFIG_FILE:-/etc/fonts/fonts.conf}")</include>"
      printf '%s\n' "$LETITEDIT_FONT_DIRS" | tr ';' '\n' | while IFS= read -r _le_d; do
        [ -n "$_le_d" ] && echo "  <dir>$(_le_xml "$_le_d")</dir>"
      done
      echo '</fontconfig>'
    } > "$_le_conf.$$" && mv "$_le_conf.$$" "$_le_conf"
  fi
  [ -f "$_le_conf" ] && export FONTCONFIG_FILE="$_le_conf" LETITEDIT_FONTCONFIG_DIRS="$LETITEDIT_FONT_DIRS"
fi
EOF

# Wrapper scripts: run these, not bin/<program> (upstream's, with the editor as letitedit)
wrapper() {  # $1 = program in bin/
  cat > "$NEW/$1" <<'EOF'
#!/bin/sh
# Runs bin/PROGRAM with the engine's folders set (release/linux/LAYOUT.md).
# The system's own programs (readlink, mkdir, md5sum) run before our libraries go on the path, so a library folder
# inherited from a letitedit that started this one is put aside and our libraries can't reach them.
_le_ld=${LD_LIBRARY_PATH-}
unset LD_LIBRARY_PATH
INSTALL_DIR=$(dirname "$(readlink -f "$0")")
HEADLESS
export LD_LIBRARY_PATH="$INSTALL_DIR/lib${_le_ld:+:$_le_ld}"
export MLT_REPOSITORY="$INSTALL_DIR/lib/mlt-7"
export MLT_DATA="$INSTALL_DIR/share/mlt-7"
export MLT_PROFILES_PATH="$INSTALL_DIR/share/mlt-7/profiles"
export MLT_MOVIT_PATH="$INSTALL_DIR/share/movit"
export FREI0R_PATH="$INSTALL_DIR/lib/frei0r-1"
export LADSPA_PATH="$INSTALL_DIR/lib/ladspa"
export QT_PLUGIN_PATH="$INSTALL_DIR/lib/qt6"
export QML2_IMPORT_PATH="$INSTALL_DIR/lib/qml"
exec "$INSTALL_DIR/bin/PROGRAM" "$@"
EOF
  sed -i "s/PROGRAM/$1/g" "$NEW/$1"
  if [ "$1" = melt ]; then
    # MLT's Qt modules (text, captions, images) refuse to start with no display unless Qt's offscreen platform is
    # asked for: a melt started with no display at all (a server, a background job) gets it; a desktop's is unchanged.
    sed -i 's/^HEADLESS$/[ -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}${QT_QPA_PLATFORM:-}" ] \&\& export QT_QPA_PLATFORM=offscreen\n. "$INSTALL_DIR\/lib\/letitedit\/fontconfig.sh"/' \
      "$NEW/$1"
  elif [ "$1" = letitedit ]; then
    # The editor's default font library is <app>/../fonts/library on Windows (beside app\); on Linux the real program
    # is in app/bin, so it would look in app/fonts/library. Name the Windows-equivalent folder when nothing else is set.
    sed -i 's/^HEADLESS$/[ -z "${LETITEDIT_FONT_DIRS+set}" ] \&\& [ -d "$INSTALL_DIR\/..\/fonts\/library" ] \&\& export LETITEDIT_FONT_DIRS="$(readlink -f "$INSTALL_DIR\/..\/fonts\/library")"\n. "$INSTALL_DIR\/lib\/letitedit\/fontconfig.sh"/' \
      "$NEW/$1"
  else
    sed -i '/^HEADLESS$/d' "$NEW/$1"
  fi
  chmod 755 "$NEW/$1"
}
for exe in letitedit melt ffmpeg ffprobe ffplay whisper-cli gopro2gpx; do
  [ -x "$NEW/bin/$exe" ] && wrapper "$exe"
done
filters=$("$NEW/ffmpeg" -hide_banner -filters | awk '{print $2}')
for filter in ass subtitles drawtext; do
  grep -Fxq "$filter" <<< "$filters" || { echo "stage: bundled FFmpeg has no $filter filter" >&2; exit 1; }
done

# Swap in
rm -rf "$DEST.old"
[ -d "$DEST" ] && mv "$DEST" "$DEST.old"
mv "$NEW" "$DEST"
rm -rf "$DEST.old"
du -sh "$DEST"
ls "$DEST" "$DEST"/bin
