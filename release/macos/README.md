# Building letitedit for macOS (Apple Silicon)

The editor and its engine, built natively for arm64 with a minimum of macOS 13.0, staged as `letitedit.app` laid out
the way upstream Shotcut lays out its macOS bundle. `LAYOUT.md` describes the result, and the tool server and the
package read it. Everything is built in one folder, `$MACBUILD` (default `~/Developer/letitedit-mac`). Nothing is
written outside that folder except Homebrew's own folder (for the build tools in step 1) and the checkouts. The build
needs no `sudo`, no full Xcode and no accounts.

## What you need

- An Apple Silicon Mac with Apple's Command Line Tools (`xcode-select --install`). Full Xcode is not needed:
  whisper.cpp's Metal shaders are embedded as source (`GGML_METAL_EMBED_LIBRARY`), so the `metal` compiler isn't
  used.
- Homebrew, with these build tools (they are only run during the build, never linked into the app):
  `brew install cmake ninja pkgconf uv autoconf automake libtool meson nasm gettext`.
- The tools checkout (this repository) and the editor checkout (letitedit's editor source, branch `letitedit`) at
  `<tools>/src`; `EDITOR_SRC=<path>` points elsewhere.
- About 12 GB of free disk space (Qt 1.8 GB, the engine's sources and build 5.5 GB, the editor's build 0.6 GB, the
  app 0.3 GB). At 4 jobs the largest step peaked at about 1 GB in one process; a 16 GB Mac with other work running
  was enough (`tests/t484/REPORT.md`).

## The steps

Run them from anywhere, in this order. Every script takes `MACBUILD` (the build folder) and `JOBS` (default 4).

    release/macos/get-qt.sh        # Qt 6.11.2 from download.qt.io (aqtinstall run by uv), then removes Qt's own FFmpeg dev links
    release/macos/build-deps.sh    # the libraries upstream takes from MacPorts, built from pinned, checksummed tarballs
    release/macos/build-engine.sh  # upstream's build-shotcut.sh, edited for arm64: FFmpeg, MLT + letitedit's patches, plugins
    release/macos/build-editor.sh  # the editor from <tools>/src (RelWithDebInfo, version 26.9.27)
    release/macos/stage.sh         # $MACBUILD/out/letitedit.app, self-contained, every binary ad-hoc signed

| Step | What it does | Cold time on an M1 Air (16 GB), 4 jobs |
|---|---|---|
| `get-qt.sh` | downloads Qt into `$MACBUILD/Qt` (1.8 GB installed) | 1 min |
| `build-deps.sh` | 24 libraries into `$MACBUILD/deps` (sources in `deps-src`, downloads in `cache/dl`) | 9 min |
| `build-engine.sh` | fetches 24 sources with git, then builds them into `$MACBUILD/engine/build` | 23 min |
| `build-editor.sh` | `$MACBUILD/build-editor/src/letitedit.app` | 4 min |
| `stage.sh` | `$MACBUILD/out/letitedit.app` (about 306 MB) | 1 min |

About 37 minutes in all, downloads included (`tests/t484/REPORT.md`).

### Options

- `build-deps.sh`: `ONLY="glib cairo"` rebuilds only the named libraries (each finished library leaves a marker in
  `deps/.done/`; delete the marker to rebuild it).
- `build-engine.sh`: `FROM=<subproject>` resumes after a failure without fetching again (e.g. `FROM=mlt`);
  `ONLY="mlt bigsh0t"` builds only those; `CLEAN="mlt"` first removes everything git doesn't track in those sources.
  The first run fetches everything, including two data files the engine's build needs and would otherwise fetch with
  `wget`: rnnoise's weights (checked against the hash in its `model_version`) and Opus's
  `opus_data-735117b.tar.gz` (checked against a pinned SHA-256). `engine/SOURCES.txt` lists every source's commit.
- `build-editor.sh`: `KEEP_GOING=1` lists every compile error in one pass.

## Checking the result

    A=$MACBUILD/out/letitedit.app/Contents/MacOS
    $A/melt -version; $A/ffmpeg -hide_banner -version; $A/whisper-cli --help | head -1
    # the engine patches' checks (weight, italic, last caption, caption range, font folders)
    python3 tests/t484/mac_engine_checks.py --app $MACBUILD/out/letitedit.app --fonts <folder with Inter and Anton> --out <dir>
    # the editor: start offscreen, open a project, ask its bridge for ping, state and open
    python3 tests/t390/bridge_ping.py --app $A --exe $A/letitedit --project tests/t390/compare.mlt --work <dir> --platform offscreen
    # frames against Windows' melt.exe
    python3 tests/t390/frame_compare.py render --app $A --fonts <Inter folder> --project tests/t390/compare.mlt --out <dir>

`frame_compare.py compare` needs Pillow and numpy. Use a venv under `$MACBUILD`, not the system Python.

## Why it's built this way

- **Upstream's method.** `build-engine.sh` runs upstream Shotcut's own `scripts/build-shotcut.sh`, with its versions,
  its configure options and its macOS branch. `build-shotcut-edit.py` makes 16 exact edits to it, and each edit must
  match, so a change upstream stops the build instead of passing silently. The edits:
  - arm64 only, instead of universal binaries;
  - MacPorts' `/opt/local` replaced by `$MACBUILD/deps`;
  - FFmpeg and VMAF built once, natively, without lipo;
  - MLT without LV2 hosting (lilv; letitedit ships no LV2 plugins);
  - bigsh0t pointed at our OpenMP;
  - the LADSPA plugins without translations;
  - no `-read_only_relocs` for x264 (Apple's arm64 linker refuses it);
  - the job count from `JOBS`.
- **The same engine as Windows and Linux.** MLT is pinned at commit `63218a28` with all eight patches in
  `release/source/mlt-patches`. FFmpeg is pinned at commit `c867e135`, configured like Linux:
  - libass, FreeType, Fontconfig, FriBidi and HarfBuzz added to upstream's set;
  - `--enable-gpl --enable-version3`;
  - no nonfree, no Vulkan.
- **macOS 13.0 and newer.** That is Qt 6.11.2's own minimum. Homebrew's libraries are built for the running macOS
  (15) only, so nothing links them: every script limits `pkg-config` to our own folders (`PKG_CONFIG_LIBDIR`).
  Homebrew supplies only the build tools.
- **Qt from the Qt Project's own binaries** (aqtinstall, no account), the same 6.11.2 as Windows and Linux. Homebrew's
  `qt` is newer and needs macOS 15.
- **`stage.sh`** copies upstream's runtime pieces (`deploy_mac`):
  - Qt's frameworks, flattened to `@rpath/<Name>.dylib` as upstream does;
  - the Qt plugins and QML modules the editor uses;
  - MLT's modules and data, frei0r, LADSPA, movit and vmaf data.

  It also:
  - rewrites every library reference to `@rpath`, keeps only the arm64 slices, and refuses any library from outside
    the build;
  - ad-hoc signs every binary, which arm64 macOS requires after its references change. Developer ID signing and
    notarization are later steps.
