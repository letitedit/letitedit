# letitedit on Linux: building the editor and its engine

Scripts that build letitedit's editor and engine for Linux in a Docker container, the way upstream Shotcut builds its
own Linux release (`src/scripts/build-shotcut.sh`), with the engine at the Windows app's MLT commit and letitedit's
patches. The result is a folder laid out as `LAYOUT.md` says (`out/app/`: wrappers `letitedit`, `melt`, `ffmpeg`,
`ffprobe`; `bin/`, `lib/`, `share/`). The per-user installer is built by `package/make-package.sh`.

## Why Ubuntu 22.04 and Qt 6.11.2

- **Ubuntu 22.04 (glibc 2.35)** is the base upstream Shotcut builds its Linux release on
  (`mltframework/shotcut-build:qt6.10.3-ubuntu22.04`, `src/.github/workflows/build-linux.yml`). A program built
  against an older glibc runs on newer systems, not the other way round, so this covers Ubuntu 22.04 and later,
  Debian 12 and later, Fedora 36 and later, Linux Mint 21 and later and their relatives. Older (20.04, Debian 11) would
  widen it a little more but would need newer compilers and libraries built by hand.
- **Qt 6.11.2**, the version the Windows build uses (MSYS2), from the Qt Project's own open-source binaries,
  downloaded by aqtinstall into `/opt/Qt/6.11.2/gcc_64` (upstream uses Qt 6.10.3 the same way, under `~/Qt`).

## What runs where

Everything third-party (apt packages, Qt, the sources of FFmpeg, MLT and the libraries) runs only inside containers
of the image `letitedit-linux-build:ubuntu22.04-qt6.11.2`, built from `Dockerfile`. `run-in-container.sh` starts each
step in a fresh container: at most 4 CPUs and 4 GB, as the calling user, at nice 10, with only these folders mounted
(never the home folder, ssh keys, git credentials, the Docker socket, never `--privileged`):

| In the container | On the build host | |
|---|---|---|
| `/work` | `$BASE/t390/work` | sources, build trees, the engine prefix (read-write) |
| `/tools` | `$BASE/t390/tools` | this repository's checkout (read-only) |
| `/editor` | `$BASE/t390/editor` | the editor's checkout (read-only) |
| `/out` | `$BASE/out` | `out/app` (read-write) |

Each step waits for the host's shared lock `$BASE/dell-heavy.lock` (other heavy jobs take it
too) and starts only when at least 6 GB of memory is available (`MIN_FREE_MB`).

## Steps

From the root of a release's source checkout (tools at the top and editor in `src/`), choose a build folder:

    export BASE="$HOME/letitedit-build"
    export TASK_DIR="$BASE/t390" TOOLS="$PWD" EDITOR="$PWD/src"
    mkdir -p "$TASK_DIR"
    bash release/linux/build-all.sh

For separate development checkouts, set `TOOLS` and `EDITOR` to their absolute paths. On an existing build
host, use its existing `BASE` and lock for every step.

For later builds, each step has a log under `$TASK_DIR/logs/`:

    "$TOOLS"/release/linux/build-all.sh                 # image, engine, editor, stage
    "$TOOLS"/release/linux/build-all.sh editor stage    # after an editor change only

| Step | Script | Takes | Result |
|---|---|---|---|
| image | `Dockerfile` | ~15 min | the build image (apt packages, cmake/meson/ninja, Qt 6.11.2) |
| engine | `build-engine.sh` | hours on 4 CPUs | `/work/engine/Shotcut/Shotcut.app` (FFmpeg, MLT, the libraries and plugins), `/work/engine/SOURCES.txt` |
| editor | `build-editor.sh` | ~1 h on 4 CPUs | `/work/build-editor/src/shotcut` |
| stage | `stage.sh` | minutes | `/out/app`, as `LAYOUT.md` says |

`build-engine.sh` runs upstream's `build-shotcut.sh` (copied from the editor checkout) twice: first only to fetch the
sources, then, after letitedit's MLT patches (`release/source/mlt-patches/*.patch`, including patches 0007 and 0008) are applied to MLT at `63218a28d21f1e64b5b9e6671b4ff9146023282c`, to configure, compile and install. Its
changes to upstream's choices: MLT pinned and patched; the editor built separately; FFmpeg without Vulkan (as on
Windows) and with libass, FreeType, Fontconfig, FriBidi and HarfBuzz for ASS, subtitles and drawtext;
whisper.cpp without its Vulkan backend (no GLSL compiler in the image); 4 compile jobs. FFmpeg is never
built with `--enable-nonfree`.

A full `build-engine.sh` run starts from an empty install prefix; `ONLY=` or `FROM=` runs that include FFmpeg first
remove FFmpeg's installed libraries, because an install over an older FFmpeg leaves its fully versioned files behind.
Both the engine build and `stage.sh` then check the prefix (`source_inventory.py --check-engine`): a second, different
file for one SONAME (libavcodec.so.63.1.102 beside a stale .103) or an FFmpeg library whose version isn't the one the
recorded FFmpeg checkout declares stops them. To repair a prefix that fails it: `ONLY=FFmpeg` for FFmpeg's files, a
full build otherwise.

Build from the editor and tools revisions used for the selected release.

## Source inventory for the Linux release

After making the `.run`, keep its `payload/letitedit` staging folder. Use the build image that produced its libraries
with the same `/work`, `/editor` and `/out` mounts. Set `OUT` for `run-in-container.sh` to the package build's output
directory so `/out` contains both the `.run` and `payload/letitedit`.

    bash release/linux/run-in-container.sh python3 /tools/release/linux/source_inventory.py \
      --payload /out/payload/letitedit --package /out/letitedit-<version>-linux-x86_64.run \
      --tag v<release-version> --editor-ref <full-editor-commit>

The script writes `LINUX-SOURCES.txt` beside the `.run`. It checks copied libraries against the sources of their
binary files in the build image: Qt's, the editor build's, the engine prefix's (against its `SOURCES.txt`), npm's
native Sharp packages (`.node` and `.wasm`), and the distribution's, looked up in its package database (`dpkg` or
`rpm`), private library folders included. If a library has no verified source, the command lists it and stops. Keep the
inventory beside the original package and checksum when preparing the public release.

### Ubuntu's source packages

`LINUX-SOURCES.txt` names the Ubuntu source package and exact version of every library copied from Ubuntu. Those source
packages go on the release as one tar, `letitedit-<version>-linux-ubuntu-sources.tar`, made beside the inventory:

    python3 -I release/linux/ubuntu_sources.py fetch --inventory LINUX-SOURCES.txt --dir <folder>    # names and sizes
    python3 -I release/linux/ubuntu_sources.py fetch --inventory LINUX-SOURCES.txt --dir <folder> --go --max-bytes <N>
    python3 -I release/linux/ubuntu_sources.py record --dir <folder>    # writes ubuntu-sources.tsv: review, commit
    python3 -I release/linux/ubuntu_sources.py tar --inventory LINUX-SOURCES.txt --dir <folder>

The folder is kept outside the repository on the build server. `fetch` lists what is new and its size; `--go` downloads
it, after the owner's yes. Check a new `.dsc` against Ubuntu's signed index before recording it. `tar` and
`make_public_repo.py` refuse when a package's source is missing, altered, or not the version the inventory names.

### The engine's sources

The sources of what `build-engine.sh` builds go on the release as a second tar,
`letitedit-<version>-linux-engine-sources.tar`, made from the engine folder the package was built from (it is only
read; no network):

    python3 -I release/linux/engine_sources.py record --engine <engine> --editor <editor>   # engine-sources.tsv: review, commit
    python3 -I release/linux/engine_sources.py tar --inventory LINUX-SOURCES.txt --engine <engine> --editor <editor>
    python3 -I release/linux/engine_sources.py attach no      # or yes: the one switch, whether releases carry it

Use the tools checkout the engine was built with: the tar holds its MLT patches and build scripts. `tar`,
`make_public_repo.py` and `publish.py` refuse a part that is missing, altered, extra or at another commit, an empty
submodule and an unknown fetched file. `attach` rewrites `engine-sources.tsv`'s first line and the wording in the notes,
the offer and `BUILD-linux.txt`; commit those together, before the package and its inventory are made.

## Checking it

`tests/t390/` (in the tools repository) has the proof scripts: `bridge_ping.py` (the editor started headless opens a
project and answers over its socket), `linux_engine_checks.py` (engine-patches' render checks on Linux) and
`frame_compare.py` (the same project rendered by Windows' and Linux's melt). `tests/t390/REPORT.md` has the commands
and results.
