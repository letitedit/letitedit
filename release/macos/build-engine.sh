#!/usr/bin/env bash
# Builds letitedit's engine for macOS on Apple Silicon (arm64, macOS 13.0 and newer): FFmpeg, MLT and the libraries
# and plugins upstream Shotcut's macOS build makes, with upstream's own script (the editor checkout's
# scripts/build-shotcut.sh) and its versions, except:
#   - MLT is commit 63218a28d21f1e64b5b9e6671b4ff9146023282c (the Windows app's 7.41.0) with letitedit's patches
#     (release/source/mlt-patches/*.patch, the set Windows and Linux ship), never MLT's HEAD;
#   - FFmpeg is commit c867e135494d97b27158d17837d254bbbb8d4f7b, the Windows and Linux app's (n9.0.2-12-gc867e13549);
#     configured like Linux (libass, FreeType, Fontconfig, FriBidi, HarfBuzz), without Vulkan, never --enable-nonfree;
#   - arm64 only: upstream builds universal binaries (arm64 and x86_64, then lipo); here every
#     CMAKE_OSX_ARCHITECTURES is arm64 and FFmpeg and VMAF build once, natively;
#   - the libraries upstream takes from MacPorts (/opt/local) come from build-deps.sh's prefix ($MACBUILD/deps);
#   - x264 without "-read_only_relocs suppress" (Apple's arm64 linker refuses that option);
#   - the editor itself is not built here (build-editor.sh builds it from the letitedit checkout);
#   - JOBS (default 4) compile jobs instead of one per CPU plus one.
# Installs into $MACBUILD/engine/build (upstream's macOS prefix); writes $MACBUILD/engine/SOURCES.txt.
#   FROM=<subproject>  resume after a failure: no fetch, the patches checked as a series, and only that subproject and
#                      the ones after it built (e.g. FROM=ladspa).
#   ONLY="<a> <b>"     no fetch; build only these subprojects (in the order given).
#   CLEAN="<a> <b>"    first remove everything git doesn't track in these subprojects' sources.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
TOOLS=$(cd "$HERE/../.." && pwd)
MACBUILD=${MACBUILD:-$HOME/Developer/letitedit-mac}
EDITOR=${EDITOR_SRC:-$TOOLS/src}
JOBS=${JOBS:-4}
MLT_COMMIT=63218a28d21f1e64b5b9e6671b4ff9146023282c
FFMPEG_COMMIT=c867e135494d97b27158d17837d254bbbb8d4f7b
ENGINE="$MACBUILD/engine"
PREFIX="$ENGINE/build"
SRC="$ENGINE/src"
PATCHES="$TOOLS/release/source/mlt-patches"
export LE_DEPS="$MACBUILD/deps"
export QTDIR=${QTDIR:-$MACBUILD/Qt/6.11.2/macos}
[ -e "$LE_DEPS/.done/libass" ] || { echo "build-engine: run build-deps.sh first ($LE_DEPS)" >&2; exit 1; }
[ -e "$QTDIR/lib/QtCore.framework" ] || { echo "build-engine: no Qt at $QTDIR (README.md, step 2)" >&2; exit 1; }
mkdir -p "$ENGINE" "$SRC"
cd "$ENGINE"

export MACOSX_DEPLOYMENT_TARGET=13.0
export CMAKE_POLICY_VERSION_MINIMUM=3.5  # CMake 4 refuses projects that ask for CMake < 3.5 without it
# bigsh0t's build runs `python`, which macOS doesn't have (python3 only): a two-line script in our own tools folder
# (not a link: /usr/bin/python3 is Apple's xcrun stub, which looks the tool up by the name it was started as)
mkdir -p "$MACBUILD/tools-bin" && rm -f "$MACBUILD/tools-bin/python"
printf '#!/bin/sh\nexec /usr/bin/python3 "$@"\n' > "$MACBUILD/tools-bin/python" && chmod +x "$MACBUILD/tools-bin/python"
export PATH="$MACBUILD/tools-bin:/opt/homebrew/opt/libtool/libexec/gnubin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export PKG_CONFIG_PATH="$LE_DEPS/lib/pkgconfig:$LE_DEPS/share/pkgconfig"  # Eigen puts eigen3.pc in share
export PKG_CONFIG_LIBDIR="$PKG_CONFIG_PATH"  # pkg-config sees only our prefixes, never Homebrew's libraries (macOS 15 only)
export ACLOCAL_PATH="/opt/homebrew/opt/gettext/share/gettext/m4"  # gettext's autoconf macros (the LADSPA plugins' autoreconf)
export CMAKE_PREFIX_PATH="$LE_DEPS"
export JOBS

# Upstream's script, edited for an arm64-only build against $LE_DEPS (each edit must match; build-shotcut-edit.py).
cp "$EDITOR/scripts/build-shotcut.sh" build-shotcut.sh
/usr/bin/python3 -I "$HERE/build-shotcut-edit.py" build-shotcut.sh

# The subprojects upstream's set_globals picks on macOS, in its order, without shotcut (and glaxnimate, off upstream).
SUBDIRS="rnnoise whisper.cpp libspatialaudio libwebp opencv opencv_contrib vmaf SVT-AV1 aom dav1d zimg"
SUBDIRS="$SUBDIRS rubberband vid.stab ladspa opus libvpx x265_git x264 movit frei0r FFmpeg mlt bigsh0t gopro2gpx"

write_conf() {  # $1 = get (fetch only) | build (configure, compile, install)
  local get=0 build=1
  [ "$1" = get ] && { get=1; build=0; }
  cat > build-shotcut.conf <<EOF
INSTALL_DIR="$ENGINE"
SOURCE_DIR="$SRC"
SUBDIRS="$SUBDIRS"
ACTION_GET=$get
ACTION_CONFIGURE=$build
ACTION_COMPILE_INSTALL=$build
ACTION_ARCHIVE=0
ACTION_CLEANUP=0
CREATE_STARTUP_SCRIPT=0
MLT_HEAD=0
MLT_REVISION="$MLT_COMMIT"
FFMPEG_HEAD=0
FFMPEG_REVISION="$FFMPEG_COMMIT"
SHOTCUT_HEAD=0
FFMPEG_SUPPORT_VULKAN=0
FFMPEG_ADDITIONAL_OPTIONS="--enable-libass --enable-libfreetype --enable-libfontconfig --enable-libfribidi --enable-libharfbuzz"
EOF
}

ALL_SUBDIRS="$SUBDIRS"
if [ -z "${FROM:-}${ONLY:-}" ]; then
  # 1. fetch every source (MLT reset first: upstream's fetch refuses a patched tree)
  [ -d "$SRC/mlt/.git" ] && git -C "$SRC/mlt" reset -q --hard && git -C "$SRC/mlt" submodule foreach -q git reset -q --hard
  write_conf get
  bash ./build-shotcut.sh -c build-shotcut.conf
fi
[ "$(git -C "$SRC/mlt" rev-parse HEAD)" = "$MLT_COMMIT" ] || { echo "build-engine: MLT is not at $MLT_COMMIT" >&2; exit 1; }
git -C "$SRC/FFmpeg" -c advice.detachedHead=false checkout -q "$FFMPEG_COMMIT"
# rnnoise's autogen.sh fetches its trained weights (rnnoise_data-<sha256>.tar.gz, BSD-3-Clause, compiled into the
# library) with wget, which macOS lacks: fetch them here with curl and check the SHA-256 the file name carries.
rn_hash=$(cat "$SRC/rnnoise/model_version")
if [ ! -f "$SRC/rnnoise/rnnoise_data-$rn_hash.tar.gz" ]; then
  curl -fsSL --retry 3 -o "$SRC/rnnoise/rnnoise_data-$rn_hash.tar.gz.part" \
    "https://media.xiph.org/rnnoise/models/rnnoise_data-$rn_hash.tar.gz"
  mv "$SRC/rnnoise/rnnoise_data-$rn_hash.tar.gz.part" "$SRC/rnnoise/rnnoise_data-$rn_hash.tar.gz"
fi
echo "$rn_hash  $SRC/rnnoise/rnnoise_data-$rn_hash.tar.gz" | shasum -a 256 -c --quiet - \
  || { echo "build-engine: rnnoise's weights differ from model_version" >&2; exit 1; }
# Opus 1.5's autogen.sh fetches its speech-model weights (opus_data-<id>.tar.gz, BSD-3-Clause; it unpacks them as
# dnn/*_data.c) with wget too: the same, against the SHA-256 recorded on 4 Dec 2026. Deep PLC, DRED and OSCE stay
# off (opus's config.h), so none of that data is compiled into libopus (mac_sources.py leaves the archive out).
op_id=$(sed -n 's/^dnn\/download_model.sh "\(.*\)"$/\1/p' "$SRC/opus/autogen.sh")
[ "$op_id" = 735117b ] || { echo "build-engine: opus asks for model $op_id; record its SHA-256 here" >&2; exit 1; }
if [ ! -f "$SRC/opus/opus_data-$op_id.tar.gz" ]; then
  curl -fsSL --retry 3 -o "$SRC/opus/opus_data-$op_id.tar.gz.part" "https://media.xiph.org/opus/models/opus_data-$op_id.tar.gz"
  mv "$SRC/opus/opus_data-$op_id.tar.gz.part" "$SRC/opus/opus_data-$op_id.tar.gz"
fi
echo "8f34305a299183509d22c7ba66790f67916a0fc56028ebd4c8f7b938458f2801  $SRC/opus/opus_data-$op_id.tar.gz" \
  | shasum -a 256 -c --quiet - || { echo "build-engine: opus's model data differs" >&2; exit 1; }
for d in ${CLEAN:-}; do
  echo "build-engine: cleaning $d"
  git -C "$SRC/$d" clean -xfdq
done

# 2. letitedit's MLT patches (as release/linux/build-engine.sh: on a resume the tree is compared with the commit plus
# the whole series; the same tree is left untouched, any other is reset and the series applied again).
PATCHED=
if [ -n "${FROM:-}${ONLY:-}" ]; then
  idx=$(mktemp)
  GIT_INDEX_FILE=$idx git -C "$SRC/mlt" read-tree HEAD
  for p in "$PATCHES"/*.patch; do GIT_INDEX_FILE=$idx git -C "$SRC/mlt" apply --cached "$p"; done
  want=$(GIT_INDEX_FILE=$idx git -C "$SRC/mlt" write-tree)
  rm -f "$idx"
  if git -C "$SRC/mlt" diff --quiet "$want" --; then
    echo "build-engine: the patches are already applied: $(cd "$PATCHES" && ls *.patch | tr '\n' ' ')"
    PATCHED=1
  else
    echo "build-engine: the tree differs from the patch series: resetting MLT and applying it again"
    git -C "$SRC/mlt" reset -q --hard
  fi
fi
if [ -z "$PATCHED" ]; then
  for p in "$PATCHES"/*.patch; do
    echo "build-engine: applying $(basename "$p")"
    git -C "$SRC/mlt" apply --check "$p"
    git -C "$SRC/mlt" apply "$p"
  done
fi

# 3. configure, compile, install
if [ -n "${FROM:-}" ]; then
  case " $SUBDIRS " in *" $FROM "*) ;; *) echo "build-engine: FROM=$FROM is not one of: $SUBDIRS" >&2; exit 64 ;; esac
  padded=" $SUBDIRS "
  rest="${padded#* $FROM }"
  SUBDIRS="$FROM ${rest% }"
  echo "build-engine: resuming with: $SUBDIRS"
fi
if [ -n "${ONLY:-}" ]; then
  SUBDIRS="$ONLY"
  echo "build-engine: building only: $SUBDIRS"
fi
touch "$ENGINE/build-in-progress"
if [ -z "${FROM:-}${ONLY:-}" ]; then
  rm -rf -- "$PREFIX"
fi
if [ -n "${FROM:-}${ONLY:-}" ] && [[ " $SUBDIRS " == *" FFmpeg "* ]]; then
  for lib in avcodec avdevice avfilter avformat avutil swresample swscale postproc; do
    rm -f -- "$PREFIX/lib/lib$lib".*dylib
  done
fi
write_conf build
bash ./build-shotcut.sh -c build-shotcut.conf
SUBDIRS="$ALL_SUBDIRS"

# 4. the source list (for the GPL source bundle and the report)
{
  echo "# Sources of $ENGINE (release/macos/build-engine.sh), $(date -u +%FT%TZ)"
  for d in $SUBDIRS; do
    [ -d "$SRC/$d/.git" ] || { echo "$d (no git checkout)"; continue; }
    echo "$d $(git -C "$SRC/$d" config --get remote.origin.url) $(git -C "$SRC/$d" rev-parse HEAD)"
  done
  echo "mlt patches: $(cd "$PATCHES" && ls *.patch | tr '\n' ' ')"
  echo "deps (build-deps.sh): $(ls "$LE_DEPS/.done" | tr '\n' ' ')"
} > "$ENGINE/SOURCES.txt"
rm -f -- "$ENGINE/build-in-progress"
cat "$ENGINE/SOURCES.txt"
echo "build-engine: done"
