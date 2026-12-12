#!/usr/bin/env bash
# Builds, for macOS arm64 with a deployment target of macOS 13.0, the libraries upstream Shotcut's macOS build takes
# from MacPorts (/opt/local in src/scripts/build-shotcut.sh): OpenMP's runtime, FFTW, libexif, libsamplerate, SDL2,
# Ogg/Vorbis/Theora, LAME, SoX, libepoxy, Eigen, and the text libraries FFmpeg is configured with on Linux
# (FreeType, FriBidi, HarfBuzz, libass, Fontconfig), Cairo with pixman and libpng (frei0r requires Cairo), and GLib
# with PCRE2 (MLT's LADSPA module). Homebrew's bottles are built for the running macOS only
# (minos 15.0 on this Mac), so they are used as build tools only, never linked.
# Installs into $MACBUILD/deps (default ~/Developer/letitedit-mac/deps), sources unpacked in $MACBUILD/deps-src,
# downloads checked against the SHA-256 below and kept in $MACBUILD/cache/dl. Each library is skipped when its marker
# deps/.done/<name> exists; ONLY="<a> <b>" rebuilds just those.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
MACBUILD=${MACBUILD:-$HOME/Developer/letitedit-mac}
JOBS=${JOBS:-4}
PREFIX="$MACBUILD/deps"
SRCROOT="$MACBUILD/deps-src"
DL="$MACBUILD/cache/dl"
export MACOSX_DEPLOYMENT_TARGET=13.0
export CMAKE_POLICY_VERSION_MINIMUM=3.5  # CMake 4 refuses projects that ask for CMake < 3.5 without it
export PATH="$PREFIX/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export PKG_CONFIG_PATH="$PREFIX/lib/pkgconfig"
export PKG_CONFIG_LIBDIR="$PREFIX/lib/pkgconfig:$(xcrun --show-sdk-path)/usr/lib/pkgconfig"
export CFLAGS="-O2 -arch arm64 -mmacosx-version-min=13.0 -I$PREFIX/include"
export CXXFLAGS="$CFLAGS"
export CPPFLAGS="-I$PREFIX/include"
export LDFLAGS="-arch arm64 -mmacosx-version-min=13.0 -L$PREFIX/lib -Wl,-headerpad_max_install_names"
mkdir -p "$PREFIX/.done" "$SRCROOT" "$DL"

# name | file | sha256 | url
SOURCES=$(cat <<'EOF'
llvm-cmake|cmake-19.1.7.src.tar.xz|11c5a28f90053b0c43d0dec3d0ad579347fc277199c005206b963c19aae514e3|https://github.com/llvm/llvm-project/releases/download/llvmorg-19.1.7/cmake-19.1.7.src.tar.xz
libomp|openmp-19.1.7.src.tar.xz|bd7e6901ab086fd268750363017935fd4a717c153dad3c2aab86cb0140d9e3fe|https://github.com/llvm/llvm-project/releases/download/llvmorg-19.1.7/openmp-19.1.7.src.tar.xz
fftw|fftw-3.3.10.tar.gz|56c932549852cddcfafdab3820b0200c7742675be92179e59e6215b340e26467|https://www.fftw.org/fftw-3.3.10.tar.gz
libexif|libexif-0.6.25.tar.xz|62f74cf3bf673a6e24d2de68f6741643718541f83aca5947e76e3978c25dce83|https://github.com/libexif/libexif/releases/download/v0.6.25/libexif-0.6.25.tar.xz
libsamplerate|libsamplerate-0.2.2.tar.xz|3258da280511d24b49d6b08615bbe824d0cacc9842b0e4caf11c52cf2b043893|https://github.com/libsndfile/libsamplerate/releases/download/0.2.2/libsamplerate-0.2.2.tar.xz
sdl2|SDL2-2.32.10.tar.gz|5f5993c530f084535c65a6879e9b26ad441169b3e25d789d83287040a9ca5165|https://github.com/libsdl-org/SDL/releases/download/release-2.32.10/SDL2-2.32.10.tar.gz
libogg|libogg-1.3.6.tar.xz|5c8253428e181840cd20d41f3ca16557a9cc04bad4a3d04cce84808677fa1061|https://downloads.xiph.org/releases/ogg/libogg-1.3.6.tar.xz
libvorbis|libvorbis-1.3.7.tar.xz|b33cc4934322bcbf6efcbacf49e3ca01aadbea4114ec9589d1b1e9d20f72954b|https://downloads.xiph.org/releases/vorbis/libvorbis-1.3.7.tar.xz
libtheora|libtheora-1.2.0.tar.xz|ebdf77a8f5c0a8f7a9e42323844fa09502b34eb1d1fece7b5f54da41fe2122ec|https://downloads.xiph.org/releases/theora/libtheora-1.2.0.tar.xz
lame|lame-3.100.tar.gz|ddfe36cab873794038ae2c1210557ad34857a4b6bdc515785d1da9e175b1da1e|https://downloads.sourceforge.net/project/lame/lame/3.100/lame-3.100.tar.gz
sox|sox-14.4.2.tar.bz2|81a6956d4330e75b5827316e44ae381e6f1e8928003c6aa45896da9041ea149c|https://downloads.sourceforge.net/project/sox/sox/14.4.2/sox-14.4.2.tar.bz2
libepoxy|libepoxy-1.5.10.tar.gz|a7ced37f4102b745ac86d6a70a9da399cc139ff168ba6b8002b4d8d43c900c15|https://github.com/anholt/libepoxy/archive/refs/tags/1.5.10.tar.gz
eigen|eigen-3.4.0.tar.gz|8586084f71f9bde545ee7fa6d00288b264a2b7ac3607b974e54d13e7162c1c72|https://gitlab.com/libeigen/eigen/-/archive/3.4.0/eigen-3.4.0.tar.gz
freetype|freetype-2.13.3.tar.xz|0550350666d427c74daeb85d5ac7bb353acba5f76956395995311a9c6f063289|https://download.savannah.gnu.org/releases/freetype/freetype-2.13.3.tar.xz
fribidi|fribidi-1.0.16.tar.xz|1b1cde5b235d40479e91be2f0e88a309e3214c8ab470ec8a2744d82a5a9ea05c|https://github.com/fribidi/fribidi/releases/download/v1.0.16/fribidi-1.0.16.tar.xz
harfbuzz|harfbuzz-10.1.0.tar.xz|6ce3520f2d089a33cef0fc48321334b8e0b72141f6a763719aaaecd2779ecb82|https://github.com/harfbuzz/harfbuzz/releases/download/10.1.0/harfbuzz-10.1.0.tar.xz
fontconfig|fontconfig-2.15.0.tar.xz|63a0658d0e06e0fa886106452b58ef04f21f58202ea02a94c39de0d3335d7c0e|https://www.freedesktop.org/software/fontconfig/release/fontconfig-2.15.0.tar.xz
pixman|pixman-0.44.2.tar.gz|6349061ce1a338ab6952b92194d1b0377472244208d47ff25bef86fc71973466|https://www.cairographics.org/releases/pixman-0.44.2.tar.gz
libpng|libpng-1.6.47.tar.xz|b213cb381fbb1175327bd708a77aab708a05adde7b471bc267bd15ac99893631|https://download.sourceforge.net/libpng/libpng-1.6.47.tar.xz
cairo|cairo-1.18.2.tar.xz|a62b9bb42425e844cc3d6ddde043ff39dbabedd1542eba57a2eb79f85889d45a|https://www.cairographics.org/releases/cairo-1.18.2.tar.xz
pcre2|pcre2-10.45.tar.bz2|21547f3516120c75597e5b30a992e27a592a31950b5140e7b8bfde3f192033c4|https://github.com/PCRE2Project/pcre2/releases/download/pcre2-10.45/pcre2-10.45.tar.bz2
glib|glib-2.84.4.tar.xz|8a9ea10943c36fc117e253f80c91e477b673525ae45762942858aef57631bb90|https://download.gnome.org/sources/glib/2.84/glib-2.84.4.tar.xz
libass|libass-0.17.3.tar.xz|eae425da50f0015c21f7b3a9c7262a910f0218af469e22e2931462fed3c50959|https://github.com/libass/libass/releases/download/0.17.3/libass-0.17.3.tar.xz
EOF
)
ORDER="llvm-cmake libomp fftw libexif libsamplerate sdl2 libogg libvorbis libtheora lame sox libepoxy eigen freetype fribidi harfbuzz fontconfig libass pixman libpng cairo sdkpc pcre2 glib"

field() { echo "$SOURCES" | awk -F'|' -v n="$1" -v i="$2" '$1 == n {print $i}'; }

# Downloads (once), checks and unpacks a source into $SRCROOT/<name>; prints that folder.
unpack() {
  local name=$1 file sha url dir
  file=$(field "$name" 2); sha=$(field "$name" 3); url=$(field "$name" 4)
  if [ ! -s "$DL/$file" ]; then
    curl -fsSL --retry 3 -o "$DL/$file.part" "$url" >&2
    mv "$DL/$file.part" "$DL/$file"
  fi
  echo "$sha  $DL/$file" | shasum -a 256 -c --quiet - >&2 || { echo "build-deps: $file: SHA-256 differs" >&2; exit 1; }
  dir="$SRCROOT/$name"
  rm -rf "$dir"; mkdir -p "$dir"
  tar -xf "$DL/$file" -C "$dir" --strip-components 1
  echo "$dir"
}

autotools() {  # $1 = source folder, then configure arguments
  local dir=$1; shift
  (cd "$dir" && ./configure --prefix="$PREFIX" --disable-static --enable-shared "$@" && make -j"$JOBS" && make install)
}

mesonbuild() {  # $1 = source folder, then meson options
  local dir=$1; shift
  (cd "$dir" && meson setup build --prefix="$PREFIX" --libdir=lib --buildtype=release --default-library=shared "$@" \
     && ninja -C build -j"$JOBS" && meson install -C build)
}

cmakebuild() {  # $1 = source folder, then cmake options
  local dir=$1; shift
  (cd "$dir" && cmake -G Ninja -B build -DCMAKE_INSTALL_PREFIX="$PREFIX" -DCMAKE_INSTALL_NAME_DIR="$PREFIX/lib" \
     -DCMAKE_BUILD_TYPE=Release -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_OSX_DEPLOYMENT_TARGET=13.0 "$@" \
     && ninja -C build -j"$JOBS" && ninja -C build install)
}

build_one() {
  local name=$1 d=
  [ "$name" = sdkpc ] || d=$(unpack "$name")  # sdkpc writes two files and has no source
  case $name in
    llvm-cmake) rm -rf "$SRCROOT/cmake"; mv "$d" "$SRCROOT/cmake" ;;  # libomp's standalone build reads ../cmake
    libomp) cmakebuild "$d" -DLIBOMP_INSTALL_ALIASES=OFF -DOPENMP_ENABLE_LIBOMPTARGET=OFF -DLIBOMP_OMPD_SUPPORT=OFF
            mkdir -p "$PREFIX/include/libomp" && cp -p "$PREFIX"/include/omp*.h "$PREFIX/include/libomp/" ;;
    fftw) autotools "$d" --enable-threads --disable-fortran
          (cd "$d" && make distclean) && autotools "$d" --enable-threads --disable-fortran --enable-float --enable-neon ;;
    libexif) autotools "$d" --disable-docs --disable-nls ;;
    libsamplerate) cmakebuild "$d" -DBUILD_SHARED_LIBS=ON -DBUILD_TESTING=OFF -DLIBSAMPLERATE_EXAMPLES=OFF ;;
    sdl2) # letitedit's patch: playback to a device that also has inputs (a USB headset, an audio interface) goes
          # through an output-only device, so macOS doesn't ask for the microphone on playback (patches/README.md)
          patch -p1 -d "$d" < "$HERE/patches/sdl2-output-without-microphone.patch"
          cmakebuild "$d" -DSDL_SHARED=ON -DSDL_STATIC=OFF -DSDL_TEST=OFF ;;
    libogg) autotools "$d" ;;
    libvorbis) # its configure adds -force_cpusubtype_ALL on Darwin, which Apple's current linker refuses (as Homebrew)
               sed -i '' 's/ -force_cpusubtype_ALL//g' "$d/configure"
               autotools "$d" --disable-docs --disable-examples ;;
    libtheora) autotools "$d" --disable-examples --disable-doc --disable-spec ;;
    lame) # its export list names lame_init_old, which 3.100 doesn't define (as Homebrew); the decoder stays (the
          # export list names its functions too)
          sed -i '' '/lame_init_old/d' "$d/include/libmp3lame.sym"
          autotools "$d" --disable-frontend --disable-gtktest ;;
    sox) # libsox for MLT's sox module (effects only): no format libraries
         # (its 2015 sources mix uint64_t and unsigned long in a function pointer, an error by default in current clang)
         CFLAGS="$CFLAGS -Wno-incompatible-function-pointer-types" autotools "$d" --without-png --without-ladspa --without-mad --without-id3tag --without-lame --without-twolame \
           --without-magic --without-flac --without-amrwb --without-amrnb --without-wavpack --without-sndfile \
           --without-opus --without-oggvorbis --without-mp3 --without-ao --without-pulseaudio --without-alsa \
           --without-oss --without-sunaudio --without-waveaudio --without-sndio --disable-openmp ;;
    libepoxy) mesonbuild "$d" -Dtests=false -Dx11=false -Degl=no ;;
    eigen) cmakebuild "$d" -DBUILD_TESTING=OFF -DEIGEN_BUILD_DOC=OFF -DEIGEN_BUILD_PKGCONFIG=ON ;;
    freetype) mesonbuild "$d" -Dbrotli=disabled -Dbzip2=disabled -Dharfbuzz=disabled -Dpng=disabled -Dzlib=system \
                -Dtests=disabled ;;
    fribidi) mesonbuild "$d" -Ddocs=false -Dtests=false -Dbin=false ;;
    harfbuzz) mesonbuild "$d" -Dfreetype=enabled -Dcoretext=enabled -Dglib=disabled -Dgobject=disabled -Dcairo=disabled \
                -Dicu=disabled -Dtests=disabled -Ddocs=disabled -Dutilities=disabled -Dintrospection=disabled ;;
    fontconfig) # its configuration is the app's own (stage.sh writes fonts.conf; FONTCONFIG_FILE names it)
                autotools "$d" --disable-docs --disable-nls --disable-cache-build --enable-libxml2=no \
                  --with-default-fonts=/System/Library/Fonts --with-add-fonts=/Library/Fonts,~/Library/Fonts ;;
    libass) autotools "$d" --enable-coretext --enable-fontconfig --disable-require-system-font-provider ;;
    pixman) mesonbuild "$d" -Dtests=disabled -Ddemos=disabled -Dgtk=disabled -Dlibpng=disabled -Da64-neon=disabled ;;
    libpng) autotools "$d" ;;
    cairo) # frei0r's cairo plugins (frei0r requires Cairo)
           mesonbuild "$d" -Dquartz=enabled -Dxlib=disabled -Dxcb=disabled -Dtests=disabled -Dglib=disabled \
             -Dpng=enabled -Dfreetype=enabled -Dfontconfig=enabled -Dspectre=disabled \
             -Dsymbol-lookup=disabled -Dgtk_doc=false -Dzlib=enabled ;;
    sdkpc) # pkg-config files for the macOS SDK's own libxml2 and libffi (system libraries on every Mac), which
           # MLT's LADSPA module and GLib ask pkg-config for
           sdk=$(xcrun --show-sdk-path)
           printf 'Name: libxml-2.0\nDescription: the macOS SDK libxml2\nVersion: 2.9.13\nCflags: -I%s/usr/include/libxml2\nLibs: -lxml2\n' "$sdk" \
             > "$PREFIX/lib/pkgconfig/libxml-2.0.pc"
           printf 'Name: libffi\nDescription: the macOS SDK libffi\nVersion: 3.4.0\nCflags: -I%s/usr/include/ffi\nLibs: -lffi\n' "$sdk" \
             > "$PREFIX/lib/pkgconfig/libffi.pc" ;;
    pcre2) cmakebuild "$d" -DBUILD_SHARED_LIBS=ON -DPCRE2_BUILD_PCRE2GREP=OFF -DPCRE2_BUILD_TESTS=OFF -DPCRE2_SUPPORT_JIT=ON ;;
    glib) # MLT's LADSPA module (jackrack/ladspa) needs GLib; no translations, no introspection. Its stand-in for
          # libintl (proxy-libintl, LGPL-2.1-or-later) at the commit glib's own wrap file names.
          rev=$(sed -n 's/^revision = //p' "$d/subprojects/proxy-libintl.wrap")
          [ -d "$DL/proxy-libintl/.git" ] || git clone -q https://github.com/frida/proxy-libintl.git "$DL/proxy-libintl"
          git -C "$DL/proxy-libintl" cat-file -e "$rev^{commit}" 2>/dev/null || git -C "$DL/proxy-libintl" fetch -q origin
          git clone -q "$DL/proxy-libintl" "$d/subprojects/proxy-libintl"
          git -C "$d/subprojects/proxy-libintl" -c advice.detachedHead=false checkout -q "$rev"
          mesonbuild "$d" -Dtests=false -Dintrospection=disabled -Dnls=disabled -Dlibmount=disabled -Dselinux=disabled \
            -Dxattr=false -Dman-pages=disabled -Ddtrace=disabled -Dsystemtap=disabled -Dsysprof=disabled \
            -Ddocumentation=false -Dlibelf=disabled -Dglib_debug=disabled --wrap-mode=nodownload ;;
    *) echo "build-deps: unknown $name" >&2; exit 64 ;;
  esac
  touch "$PREFIX/.done/$name"
}

for name in ${ONLY:-$ORDER}; do
  if [ -z "${ONLY:-}" ] && [ -e "$PREFIX/.done/$name" ]; then continue; fi
  echo "build-deps: $name"
  build_one "$name"
done
echo "build-deps: done ($PREFIX)"
