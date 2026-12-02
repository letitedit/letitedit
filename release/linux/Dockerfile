# letitedit's Linux build environment (release/linux/README.md).
#
# Ubuntu 22.04 (glibc 2.35), the base upstream Shotcut builds its Linux release on
# (mltframework/shotcut-build:qt6.10.3-ubuntu22.04): what is built here runs on that and every newer desktop distro.
# Qt comes from the Qt Project's own open-source binaries (LGPL/GPL), fetched by aqtinstall (MIT) into /opt/Qt, the
# same layout as upstream's ~/Qt/<version>/gcc_64. Nothing from the host is copied in; the build itself runs as a
# normal user with only /work and the read-only sources mounted (run-in-container.sh).
FROM ubuntu:22.04

ARG QT_VERSION=6.11.2
ARG AQT_VERSION=3.3.0
ENV DEBIAN_FRONTEND=noninteractive LANG=C.UTF-8 LC_ALL=C.UTF-8

# Build tools and the system libraries upstream's build-shotcut.sh expects on Linux.
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential git ca-certificates curl wget xz-utils bzip2 unzip file patch patchelf \
      pkg-config autoconf automake libtool libtool-bin autopoint gettext nasm yasm \
      python3 python3-pip python3-dev python3-venv perl libxml-parser-perl \
      libx11-dev libx11-xcb-dev libxext-dev libxrender-dev libxi-dev libxfixes-dev libxrandr-dev \
      libxkbcommon-dev libxkbcommon-x11-dev libxcb1-dev libxcb-cursor0 libxcb-icccm4 libxcb-image0 \
      libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1 libxcb-xinput0 \
      libgl1-mesa-dev libegl1-mesa-dev libglu1-mesa-dev libopengl-dev libgles2-mesa-dev libepoxy-dev libeigen3-dev \
      libfontconfig1-dev libfreetype6-dev libharfbuzz-dev libfribidi-dev libwayland-dev \
      libdbus-1-dev libpulse-dev libasound2-dev libsdl2-dev libjack-jackd2-dev \
      libxml2-dev libsamplerate0-dev libsox-dev libfftw3-dev libexif-dev \
      libvorbis-dev libtheora-dev libogg-dev libmp3lame-dev libva-dev libvdpau-dev libdrm-dev \
      zlib1g-dev libssl-dev libglib2.0-dev libgtk-3-0 \
      xvfb xauth fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Newer cmake, meson and ninja than 22.04 has (dav1d, libvmaf, SVT-AV1 and Qt 6.11's own config files want them).
RUN python3 -m pip install --no-cache-dir "cmake==3.31.6" "meson==1.7.0" "ninja==1.11.1.4" "aqtinstall==${AQT_VERSION}"

# Qt: the modules the editor and MLT's qt6/glaxnimate modules link (CMakeLists.txt) plus the ones install_shotcut_linux
# copies (wayland, imageformats, shadertools for multimedia).
RUN aqt install-qt linux desktop ${QT_VERSION} linux_gcc_64 -O /opt/Qt \
      -m qtcharts qtmultimedia qtwebsockets qtimageformats qtshadertools qtwaylandcompositor \
    && rm -rf /opt/Qt/*/gcc_64/doc /opt/Qt/*/gcc_64/examples \
    && ls /opt/Qt/${QT_VERSION}/gcc_64/lib/libQt6Core.so.6

ENV QTDIR=/opt/Qt/${QT_VERSION}/gcc_64

# xmllint (libxml2-utils) and Perl's List::MoreUtils for the swh LADSPA plugins' build, lilv and ladspa.h for MLT's
# LADSPA/LV2 module, Cairo for frei0r, a `python` command for bigsh0t's QML step,
# the Vulkan headers for the editor's HDR preview window (QVulkanInstance); and for the proof checks only (tests/t390): Pillow to
# compare frames, Liberation fonts (OFL / GPL with font exception) as the static Arial-metric face check_engine.py's
# weight rows need. (A late layer, so adding to it doesn't fetch Qt again.)
RUN apt-get update && apt-get install -y --no-install-recommends libxml2-utils liblist-moreutils-perl liblilv-dev ladspa-sdk libcairo2-dev python-is-python3 libvulkan-dev python3-pil fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

# Qt's binary package carries FFmpeg 7's libraries for Qt Multimedia, with unversioned development links
# (libavcodec.so ...) in its lib folder. MLT's FFmpeg search (given Qt's folder as a prefix, as upstream's script does)
# found those before the engine's own FFmpeg and linked a mix of the two, and every melt render failed. The links go;
# the versioned files stay for Qt's own multimedia plugin.
RUN cd /opt/Qt/*/gcc_64/lib && rm -f libavcodec.so libavformat.so libavutil.so libswresample.so libswscale.so \
      libavfilter.so libavdevice.so && ! ls lib*av*.so lib*sw*.so 2>/dev/null

# ASS/subtitles in FFmpeg. The other text development libraries are in the base build layer above.
RUN apt-get update && apt-get install -y --no-install-recommends libass-dev \
    && rm -rf /var/lib/apt/lists/*
