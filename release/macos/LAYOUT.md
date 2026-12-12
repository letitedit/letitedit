# letitedit on macOS: the app bundle's layout (T484)

What the macOS build stages (`release/macos/stage.sh`, into `~/Developer/letitedit-mac/out/letitedit.app` on the
build Mac) and what the tool server (`bridge/`, T485) and the package (T486) can rely on. It follows upstream Shotcut's
macOS bundle (`deploy_mac` in `src/scripts/build-shotcut.sh`) and holds what Windows' `app\` holds. Apple Silicon
(arm64) only; every binary is built for **macOS 13.0 or newer** (Qt 6.11.2's own minimum).

**Unlike Linux there are no wrapper scripts and no variables to set**: every program runs straight from
`Contents/MacOS`, finds its libraries through `@executable_path/../Frameworks` and MLT finds its modules and data
relative to the program (MLT's `RELOCATABLE` build, on by default on macOS). Start them by their full path in the
bundle; a symbolic link to them elsewhere does not work for `melt` (MLT reads the path it was started by).

## The bundle

    letitedit.app/Contents/
      Info.plist                 CFBundleExecutable letitedit, CFBundleIdentifier app.letitedit.letitedit (T486 may change it)
      MacOS/
        letitedit                the editor (Windows: app\letitedit-YYYYMMDD.N.exe)
        melt                     the export engine (Windows: app\melt.exe)
        ffmpeg ffprobe ffplay    (Windows: app\ffmpeg.exe, ...)
        whisper-cli              whisper.cpp with Metal (Windows: app\whisper-cli.exe, there with CUDA/Vulkan)
        gopro2gpx
      Frameworks/                Qt's frameworks (QtCore.framework, ...), libmlt-7, libmlt++-7, FFmpeg's libav*,
                                 the codec and effect libraries, libomp, libwhisper/libggml*
      PlugIns/
        mlt/                     MLT's modules (libmltqt6.so, libmltplus.so, libmltavformat.so, ...;
                                 Windows: app\lib\mlt\*.dll; Linux: app/lib/mlt-7)
        frei0r-1/  ladspa/       effect plugins
        qt/                      Qt's plugins (platforms, imageformats, multimedia, sqldrivers, iconengines, tls, ...)
      Resources/
        qt.conf                  Plugins=PlugIns/qt, Qml2Imports=Resources/qml
        mlt/                     MLT's data: profiles, presets, module metadata (Windows: app\share\mlt)
        qml/                     Qt's QML modules
        shotcut/                 the editor's run-time files: qml/ (views, filters), translations/
        movit/  vmaf/            (Windows: app\share\movit, app\share\vmaf)
        fonts/fonts.conf         Fontconfig's configuration for ffmpeg's drawtext (below)
        letitedit.icns

| What | Windows | Linux | macOS |
|---|---|---|---|
| A program | `app\<name>.exe` | `app/<name>` (wrapper) | `letitedit.app/Contents/MacOS/<name>` (the real program) |
| MLT modules | `app\lib\mlt` | `app/lib/mlt-7` | `Contents/PlugIns/mlt` (fixed; `MLT_REPOSITORY` is not read) |
| MLT data | `app\share\mlt` | `app/share/mlt-7` | `Contents/Resources/mlt` (`MLT_DATA` overrides it) |
| Variables a caller must set | none | the wrapper sets them | none (see Fonts for `FONTCONFIG_FILE`) |
| `melt` with no display | works | needs `QT_QPA_PLATFORM=offscreen` (the wrapper sets it) | works from a background process in a logged-in session (Cocoa platform); over SSH or with no session use `QT_QPA_PLATFORM=offscreen` |

## The tools root

The editor finds the letitedit root (the folder holding `bridge/letitedit_mcp.py`, `chat/`, `instances/`,
`appdata/`) as on Windows and Linux (`src/src/letitedit/airoot.h`): `LETITEDIT_ROOT` when it names such a folder; else
the editor program's folder or one of the folders above it, which on macOS reaches four levels up from
`Contents/MacOS`, so **`<root>/app/letitedit.app`** is found (MacOS, Contents, letitedit.app, app, root); else the
per-user folder **`~/Library/Application Support/letitedit`**. The editor puts the root it found into `LETITEDIT_ROOT`
for every process it starts.

For the tool server: the build and dev layout is `<root>/app/letitedit.app`, the same `<root>/app/` as Windows and
Linux, so the programs are `<root>/app/letitedit.app/Contents/MacOS/<name>`. The editor's own helper programs are
always taken from its own bundle (`QCoreApplication::applicationDirPath()`, i.e. `Contents/MacOS`), wherever the root
is. Where a tool is handed the editor's program folder (the rendered preview's worker gets `--app <dir>`), that folder
is `Contents/MacOS` on macOS. Where the installed package keeps the root (inside the bundle, beside it, or in
Application Support with the bundle in `/Applications`) is T486's decision; `LETITEDIT_ROOT` covers any of them.

## Fonts

The engine's patched qt module reads `LETITEDIT_FONT_DIRS` exactly as on Windows (`;`-separated folders, searched
for .ttf/.otf/.ttc/.otc). With it unset, the editor uses `<root>/fonts/library` when that folder exists (on macOS the
root's, not a folder beside the program: the program sits inside the bundle) and exports the value to every process it
starts, so its `melt` exports load the same fonts. Qt draws text with Core Text on macOS (no Fontconfig involved).

`ffmpeg` is built with libass (Core Text first, then Fontconfig) and drawtext with Fontconfig, as on Linux. Fontconfig
needs a configuration to find fonts by name (`drawtext=font=...`): set `FONTCONFIG_FILE` to
`Contents/Resources/fonts/fonts.conf` (it lists `/System/Library/Fonts`, `/Library/Fonts`, `~/Library/Fonts`, and
includes `~/Library/Caches/letitedit/fonts.d/*.conf` if present, where a caller can name more folders; its cache is
`~/Library/Caches/letitedit/fontconfig`). `drawtext=fontfile=...` and libass's `ass`/`subtitles` filters work without it.

## The editor's bridge

The same newline-delimited JSON requests as on Windows and Linux (`{"id": 1, "method": "ping"}` and the rest), over
Qt's local socket: a Unix socket file `QDir::tempPath()/<name>`, which on macOS is under the per-user `$TMPDIR`
(`/var/folders/.../T/letitedit-bridge`, or `letitedit-<instance>` for `LETITEDIT_INSTANCE`), not `/tmp`.
`<root>/instances/<instance>/editor.json` names it: `pipe` is the name, `socket` the socket file's full path;
connect to `socket` (Python: `socket.socket(socket.AF_UNIX)`, `.connect(path)`).

## What the editor expects from the tool side (T485, T486)

- **Python:** the editor starts the tool server and its helpers with the chat settings' `python`. When that is empty
  it uses `<root>/env/bin/python` (`src/src/letitedit/chat/aichatsettings.cpp`, the same on Linux); failing that its
  fallback is a Windows path, so a macOS install must ship `<root>/env/bin/python` or write `python` into the settings.
- **The tool server:** `<root>/bridge/letitedit_mcp.py`; the chat prompt `<root>/chat/panel-prompt.md`.
- **The AIs' programs:** besides `PATH`, the editor looks for `~/.local/bin/claude` (the native installer) and
  `~/.claude/local/claude` (`ConnectAi::claudeExe`). T486 checks Codex the same way.
- **Its own folders:** settings in the `--appdata` folder when given (the editor's usual `appdata`), else Qt's
  per-user places; its cache (the QML cache, the first-open read-ahead list) is always
  `~/Library/Caches/letitedit/letitedit` (`QStandardPaths::CacheLocation`, which ignores `HOME` on macOS), so a test
  window writes there too.

## Text: the same fonts, drawn by Core Text

Measured on the Mac against Windows' `melt.exe` (`tests/t484/REPORT.md`): the same words, the same weight and place,
but Inter (a variable font) comes out about 3% narrower than on Windows (Linux: 1.5% wider); the cause is not
established. And a variable font loaded from `LETITEDIT_FONT_DIRS` draws 800 as its 700 (Windows and Linux draw a
heavier 800); 400 and 700 are its real Regular and Bold. Static fonts were not measured apart.

## Not built or different on macOS

- The AI terminal's program screen is Windows-only (ConPTY); on macOS, as on Linux, the chat panel's bubbles are the way.
- whisper.cpp uses Metal and Accelerate (no OpenBLAS, no Vulkan or CUDA).
- FFmpeg without Vulkan (as on Windows and Linux); hardware encoding through VideoToolbox is FFmpeg's default on macOS.
- The Windows-only parts (Direct3D preview, the live code overlay, WebView2, the off-screen test windows) are not
  built. Test windows on macOS run with `QT_QPA_PLATFORM=offscreen` or on the desktop.
- Nothing is signed yet (T487): Gatekeeper refuses the bundle when it comes from a download; a local build runs.
