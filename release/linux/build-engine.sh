#!/usr/bin/env bash
# Builds letitedit's engine for Linux inside the build image (run through run-in-container.sh; release/linux/README.md):
# FFmpeg, MLT and the libraries and plugins upstream Shotcut's Linux build makes, with upstream's own script
# (the editor checkout's scripts/build-shotcut.sh) and its versions, except:
#   - MLT is commit 63218a28d21f1e64b5b9e6671b4ff9146023282c (the Windows app's 7.41.0) with letitedit's patches
#     (/tools/release/source/mlt-patches/*.patch, the set the Windows release ships), never MLT's HEAD;
#   - FFmpeg is commit c867e135494d97b27158d17837d254bbbb8d4f7b, the Windows app's (its ffmpeg -version says
#     n9.0.2-12-gc867e13549), not the moving head of release/9.0 upstream's script takes;
#   - the editor itself is not built here (build-editor.sh builds it from the letitedit checkout);
#   - FFmpeg without Vulkan, like the Windows build (--disable-vulkan there); never --enable-nonfree;
#   - whisper.cpp without its Vulkan backend (the image has no GLSL compiler); OpenBLAS as upstream;
#   - JOBS (default 4) compile jobs instead of one per CPU plus one.
# Installs into /work/engine/Shotcut/Shotcut.app (upstream's prefix); writes /work/engine/SOURCES.txt (every source
# and its commit). A full build starts with an empty install prefix. Source checkouts are reused.
#   FROM=<subproject>  resume after a failure: no fetch, the patches checked as a series, and only that subproject and the
#                      ones after it built (e.g. FROM=ladspa).
#   ONLY="<a> <b>"     no fetch; build only these subprojects (in the order given).
#   CLEAN="<a> <b>"    first remove everything git doesn't track in these subprojects' sources (generated files left
#                      by a failed run), so they are configured and built from scratch.
set -euo pipefail
JOBS=${JOBS:-4}
MLT_COMMIT=63218a28d21f1e64b5b9e6671b4ff9146023282c
FFMPEG_COMMIT=c867e135494d97b27158d17837d254bbbb8d4f7b
ENGINE=/work/engine
PREFIX="$ENGINE/Shotcut/Shotcut.app"
SRC="$ENGINE/src"
PATCHES=/tools/release/source/mlt-patches
mkdir -p "$ENGINE" "$SRC"
cd "$ENGINE"

# Upstream's script, with the job count and the two Vulkan switches changed (each edit is checked).
cp /editor/scripts/build-shotcut.sh build-shotcut.sh
sed -i 's/^  MAKEJ=\$(( \$CPUS + 1 ))$/  MAKEJ=${JOBS:-4}/' build-shotcut.sh
grep -q '^  MAKEJ=${JOBS:-4}$' build-shotcut.sh || { echo "build-engine: MAKEJ line not found" >&2; exit 1; }
sed -i 's/ -D GGML_VULKAN=1"/"/' build-shotcut.sh
! grep -q 'GGML_VULKAN=1' build-shotcut.sh || { echo "build-engine: GGML_VULKAN edit failed" >&2; exit 1; }
# OpenCV without Intel's IPP (closed source, statically linked into libopencv_core by default).
sed -i 's/ -D WITH_LAPACK=OFF / -D WITH_LAPACK=OFF -D WITH_IPP=OFF /' build-shotcut.sh
grep -q -- '-D WITH_LAPACK=OFF -D WITH_IPP=OFF ' build-shotcut.sh || { echo "build-engine: WITH_IPP edit failed" >&2; exit 1; }

# The subprojects upstream's set_globals picks on Linux, in its order, without shotcut (and glaxnimate, off upstream).
SUBDIRS="rnnoise OpenBLAS whisper.cpp libspatialaudio libwebp opencv opencv_contrib vmaf SVT-AV1 aom dav1d zimg"
SUBDIRS="$SUBDIRS rubberband vid.stab ladspa nv-codec-headers opus libvpx x265_git x264 movit frei0r FFmpeg mlt"
SUBDIRS="$SUBDIRS bigsh0t gopro2gpx"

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
for d in ${CLEAN:-}; do
  echo "build-engine: cleaning $d"
  git -C "$SRC/$d" clean -xfdq
done

# 2. letitedit's MLT patches. On a resume the tree is compared with MLT's commit plus the whole series (made in a
# throwaway index, as patches touching the same lines can't be checked one by one): the same tree is left untouched
# (nothing rebuilds), any other is reset to the commit and the series applied again.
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
if [ -z "${PATCHED:-}" ]; then
  for p in "$PATCHES"/*.patch; do
    echo "build-engine: applying $(basename "$p")"
    git -C "$SRC/mlt" apply --check "$p"
    git -C "$SRC/mlt" apply "$p"
  done
fi

# 3. configure, compile, install (on a resume: FROM and the subprojects after it)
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
# An install over an older FFmpeg leaves its fully versioned .so files behind, even when its SONAME
# links now select the new build. Start that component's install from an empty set on partial builds too.
touch "$ENGINE/build-in-progress"
if [ -z "${FROM:-}${ONLY:-}" ]; then
  rm -rf -- "$PREFIX"
fi
if [ -n "${FROM:-}${ONLY:-}" ] && [[ " $SUBDIRS " == *" opencv "* ]]; then
  # a fresh build folder and none of the old install (its IPP licence files included); downloads in src/opencv/.cache stay
  rm -rf -- "$SRC/opencv/build" "$PREFIX"/lib/libopencv_* "$PREFIX"/{include,share,lib/cmake}/opencv4 \
    "$PREFIX/share/licenses/opencv4" "$PREFIX/lib/pkgconfig/opencv4.pc" "$PREFIX"/bin/{opencv_version,setup_vars_opencv4.sh}
fi
if [ -n "${FROM:-}${ONLY:-}" ] && [[ " $SUBDIRS " == *" FFmpeg "* ]]; then
  for lib in avcodec avdevice avfilter avformat avutil swresample swscale postproc; do
    rm -f -- "$PREFIX/lib/lib$lib.so" "$PREFIX/lib/lib$lib.so."*
  done
fi
write_conf build
bash ./build-shotcut.sh -c build-shotcut.conf
BUILT="$SUBDIRS"
SUBDIRS="$ALL_SUBDIRS"

# 4. the source list (for the GPL source bundle and the report)
record=$(mktemp "$ENGINE/SOURCES.XXXXXXXX")
{
  echo "# Sources of /work/engine (build-engine.sh), $(date -u +%FT%TZ)"
  for d in $SUBDIRS; do
    if [[ " $BUILT " != *" $d "* ]] && [ -f "$ENGINE/SOURCES.txt" ]; then
      # The checkout can move independently of the binaries of a component that wasn't rebuilt.
      awk -v name="$d" '$1 == name' "$ENGINE/SOURCES.txt"
      continue
    fi
    [ -d "$SRC/$d/.git" ] || { echo "$d (no git checkout)"; continue; }
    echo "$d $(git -C "$SRC/$d" config --get remote.origin.url) $(git -C "$SRC/$d" rev-parse HEAD)"
  done
  echo "mlt patches: $(cd "$PATCHES" && ls *.patch | tr '\n' ' ')"
} > "$record"
python3 /tools/release/linux/source_inventory.py --check-engine "$PREFIX" "$record" "$SRC/FFmpeg"
mv -f -- "$record" "$ENGINE/SOURCES.txt"
rm -f -- "$ENGINE/build-in-progress"
cat "$ENGINE/SOURCES.txt"
echo "build-engine: done"
