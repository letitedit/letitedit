#!/bin/sh
# Which system libraries the letitedit app folder needs that this computer lacks (install.sh runs it before
# installing). Prints nothing when all are there; otherwise "lib: <name> (for <what>)" lines and, when this system's
# package manager is known, one "install: sudo apt install ..." or "install: sudo dnf install ..." line.
#
#   sh check_libraries.sh <app folder>
#
# Only the programs and engine parts letitedit needs are checked (the editor, melt, ffmpeg, ffprobe, Qt's X11 and
# Wayland window code, the engine's main modules); an optional engine module whose library is missing (JACK audio,
# say) is skipped by the engine itself, as on Windows.
APP=${1:?usage: check_libraries.sh <app folder>}
export LD_LIBRARY_PATH="$APP/lib"
command -v ldd >/dev/null || exit 0
files="$APP/bin/letitedit $APP/bin/melt $APP/bin/ffmpeg $APP/bin/ffprobe $APP/lib/qt6/platforms/libqxcb.so"
for m in core avformat qt6 plus plusgpl xml sdl2 resample frei0r kdenlive normalize oldfilm rtaudio sox vid.stab; do
  [ -f "$APP/lib/mlt-7/libmlt$m.so" ] && files="$files $APP/lib/mlt-7/libmlt$m.so"
done
missing=$(for f in $files; do
  [ -f "$f" ] || continue
  ldd "$f" 2>/dev/null | awk '/not found/ {print $1}'
done | sort -u)
[ -n "$missing" ] || exit 0

# the package that has each library: Debian/Ubuntu, Fedora
pkg() {  # pkg <library> <apt|dnf>
  case "$1:$2" in
    libGL.so.*:apt|libGLX.so.*:apt) echo libgl1 ;;       libGL.so.*:dnf|libGLX.so.*:dnf) echo libglvnd-glx ;;
    libOpenGL.so.*:apt) echo libopengl0 ;;               libOpenGL.so.*:dnf) echo libglvnd-opengl ;;
    libEGL.so.*:apt) echo libegl1 ;;                     libEGL.so.*:dnf) echo libglvnd-egl ;;
    libX11.so.*:apt) echo libx11-6 ;;                    libX11.so.*:dnf) echo libX11 ;;
    libX11-xcb.so.*:apt) echo libx11-xcb1 ;;             libX11-xcb.so.*:dnf) echo libX11-xcb ;;
    libxcb.so.*:apt) echo libxcb1 ;;                     libxcb*.so.*:dnf) echo libxcb ;;
    libxcb-glx.so.*:apt) echo libxcb-glx0 ;;
    libxcb-randr.so.*:apt) echo libxcb-randr0 ;;         libxcb-render.so.*:apt) echo libxcb-render0 ;;
    libxcb-shm.so.*:apt) echo libxcb-shm0 ;;
    libxkbcommon.so.*:apt) echo libxkbcommon0 ;;         libxkbcommon.so.*:dnf) echo libxkbcommon ;;
    libfontconfig.so.*:apt) echo libfontconfig1 ;;       libfontconfig.so.*:dnf) echo fontconfig ;;
    libfreetype.so.*:apt) echo libfreetype6 ;;           libfreetype.so.*:dnf) echo freetype ;;
    libgraphite2.so.*:apt) echo libgraphite2-3 ;;        libgraphite2.so.*:dnf) echo graphite2 ;;
    libbrotli*.so.*:apt) echo libbrotli1 ;;              libbrotli*.so.*:dnf) echo brotli ;;
    libglib-2.0.so.*:apt|libgobject-2.0.so.*:apt|libgthread-2.0.so.*:apt|libgio-2.0.so.*:apt) echo libglib2.0-0 ;;
    libglib-2.0.so.*:dnf|libgobject-2.0.so.*:dnf|libgthread-2.0.so.*:dnf|libgio-2.0.so.*:dnf) echo glib2 ;;
    libasound.so.*:apt) echo libasound2 ;;               libasound.so.*:dnf) echo alsa-lib ;;
    libcairo.so.*:apt) echo libcairo2 ;;                 libcairo.so.*:dnf) echo cairo ;;
    libdrm.so.*:apt) echo libdrm2 ;;                     libdrm.so.*:dnf) echo libdrm ;;
    libgbm.so.*:apt) echo libgbm1 ;;                     libgbm.so.*:dnf) echo mesa-libgbm ;;
    libwayland-client.so.*:apt) echo libwayland-client0 ;;  libwayland-*.so.*:dnf) echo libwayland-client libwayland-cursor libwayland-egl ;;
    libwayland-cursor.so.*:apt) echo libwayland-cursor0 ;;  libwayland-egl.so.*:apt) echo libwayland-egl1 ;;
    libpulse.so.*:apt) echo libpulse0 ;;                 libpulse.so.*:dnf) echo pulseaudio-libs ;;
    libdbus-1.so.*:apt) echo libdbus-1-3 ;;              libdbus-1.so.*:dnf) echo dbus-libs ;;
    libsystemd.so.*:apt) echo libsystemd0 ;;             libsystemd.so.*:dnf) echo systemd-libs ;;
    liblzma.so.*:apt) echo liblzma5 ;;                   liblzma.so.*:dnf) echo xz-libs ;;
    libz.so.*:apt) echo zlib1g ;;                        libz.so.*:dnf) echo zlib ;;
    libexpat.so.*:apt) echo libexpat1 ;;                 libexpat.so.*:dnf) echo expat ;;
    libpng16.so.*:apt) echo libpng16-16 ;;               libpng16.so.*:dnf) echo libpng ;;
    *) echo "" ;;
  esac
}
if command -v apt-get >/dev/null; then pm=apt; cmd="sudo apt install"
elif command -v dnf >/dev/null; then pm=dnf; cmd="sudo dnf install"
else pm=; cmd=; fi
pkgs=
for l in $missing; do
  echo "lib: $l"
  [ -n "$pm" ] && pkgs="$pkgs $(pkg "$l" "$pm")"
done
if [ "$pm" = apt ] && command -v apt-cache >/dev/null; then
  # Ubuntu 24.04 and Debian 13 renamed many libraries for 64-bit time (libasound2 -> libasound2t64); the old name is
  # then only a virtual package, which apt refuses to install. Name the new package where the system has one.
  named=
  for p in $pkgs; do
    if apt-cache show --no-all-versions "${p}t64" >/dev/null 2>&1; then named="$named ${p}t64"; else named="$named $p"; fi
  done
  pkgs=$named
fi
pkgs=$(echo $pkgs | tr ' ' '\n' | sort -u | tr '\n' ' ')
[ -n "$pm" ] && [ -n "$(echo $pkgs)" ] && echo "install: $cmd $pkgs"
exit 0
