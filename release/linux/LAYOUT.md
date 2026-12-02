# letitedit on Linux: the app folder's layout (T390)

What the Linux build stages (`release/linux/stage.sh`; on the build host `$HOME/letitedit-build/out/app/`) and
what the tool server (`bridge/`, T391) and the package (T392) can rely on. It mirrors Windows' `app\` in what it holds
and upstream Shotcut's Linux folder in how it is laid out: **run the wrapper scripts at the top, never `bin/<program>`
directly** (the wrappers set the library and engine folders; the real programs need them).

## The folder

    app/
      letitedit          the editor (wrapper; Windows: app\letitedit-YYYYMMDD.N.exe)
      melt               the export engine (wrapper; Windows: app\melt.exe)
      ffmpeg ffprobe     (wrappers; Windows: app\ffmpeg.exe, app\ffprobe.exe)
      ffplay whisper-cli gopro2gpx   (wrappers, when built; Windows: the same names with .exe)
      COPYING
      bin/               the real programs (letitedit, melt, ffmpeg, ffprobe, ...) and qt.conf
      lib/               libmlt-7.so.7, libmlt++-7.so.7, FFmpeg's libav*.so, Qt 6 (libQt6*.so.6), ICU, the codec libraries
      lib/mlt-7/         MLT's modules (libmltqt6.so, libmltplus.so, libmltavformat.so, ...; Windows: app\lib\mlt\*.dll)
      lib/frei0r-1/ lib/ladspa/    effect plugins (Windows: app\lib\frei0r-1, app\lib\ladspa)
      lib/qt6/           Qt's plugins (platforms, imageformats, multimedia, sqldrivers, ...)
      lib/qml/           Qt's QML modules
      share/mlt-7/       MLT's data: profiles, presets, module metadata (Windows: app\share\mlt)
      share/movit/ share/vmaf/     (Windows: app\share\movit, app\share\vmaf)
      share/shotcut/     the editor's run-time files: qml/ (views, filters), elements/, translations/
                         (Windows: app\share\shotcut)

Differences from Windows a caller must know:

| What | Windows | Linux |
|---|---|---|
| Program names | `<name>.exe` | `<name>` (no extension), the wrapper at the top of `app/` |
| Which editor build | `app\ai-assist-executable.txt` names the promoted exe | `app/letitedit` (one editor per folder; the package decides versions, T392) |
| MLT modules | `app\lib\mlt` | `app/lib/mlt-7` (`MLT_REPOSITORY`, set by the wrappers) |
| MLT data | `app\share\mlt` | `app/share/mlt-7` (`MLT_DATA`, `MLT_PROFILES_PATH`, set by the wrappers) |
| A melt started without the wrapper | works (DLLs beside it) | fails to find its libraries and modules: start `app/melt`, or set the wrapper's variables yourself |

The wrappers set: `LD_LIBRARY_PATH=app/lib`, `MLT_REPOSITORY=app/lib/mlt-7`, `MLT_DATA=app/share/mlt-7`,
`MLT_PROFILES_PATH=app/share/mlt-7/profiles`, `MLT_MOVIT_PATH=app/share/movit`, `FREI0R_PATH=app/lib/frei0r-1`,
`LADSPA_PATH=app/lib/ladspa`, `QT_PLUGIN_PATH=app/lib/qt6`, `QML2_IMPORT_PATH=app/lib/qml`. Programs the editor starts
itself (its own `bin/melt` for exports) inherit them. The wrappers run the system's programs (`readlink`, `mkdir`)
with no library folder of ours set, and the folder holds none of the base system's libraries (`libsystemd`,
`libdbus-1`, `liblzma`, `libcap`, `libgcrypt`): an older copy of one of those in front of the system's stops programs
the editor or a person's other software starts.

**melt with no display.** MLT's Qt modules (text, captions, images) refuse to start on Linux when there is no display
(`DISPLAY` and `WAYLAND_DISPLAY` both unset) unless `QT_QPA_PLATFORM=offscreen`. The `melt` wrapper sets that itself
when none of the three is set (a server, a background job, a container); on a desktop it changes nothing. A caller that
runs `bin/melt` directly, or sets `QT_QPA_PLATFORM` to something else with no display, must handle it.

## Fonts

The engine's patched qt module reads `LETITEDIT_FONT_DIRS` exactly as on Windows (patch `0001-mlt-qt-fontdirs`): the
folders of letitedit's font library, **separated by `;` on Linux too** (not `:`), searched recursively for
.ttf/.otf/.ttc/.otc. It takes effect in a melt (or another program where MLT makes the Qt application); the editor loads
the same folders itself. Other fonts come from fontconfig (the system's fonts); the app folder ships none.

**Variable fonts need fontconfig on Linux.** A variable font (Inter and many of the library's families) loaded the way
the patch and the editor load fonts (`QFontDatabase::addApplicationFont`) draws at one fixed weight on Linux whatever
weight is asked (measured: Inter at 400, 700 and 800 lit the same pixels); the same files seen through fontconfig draw
every weight. So the `letitedit` and `melt` wrappers also give the folders in `LETITEDIT_FONT_DIRS` to fontconfig: a
small file under `~/.cache/letitedit/fonts-<key>.conf` that includes the system's configuration (or the
`FONTCONFIG_FILE` already set) and lists the folders, named by `FONTCONFIG_FILE` (`app/lib/letitedit/fontconfig.sh`).
Programs the editor starts inherit it. A caller that starts `bin/melt` directly must set `FONTCONFIG_FILE` the same way.

**The editor's default font library.** With `LETITEDIT_FONT_DIRS` unset, the editor looks for `<its folder>/../fonts/library`
(`src/src/main.cpp`): on Windows that is `<root>\fonts\library`, beside `app\`; on Linux the real program is in
`app/bin`, so it would look in `app/fonts/library`. The `letitedit` wrapper therefore sets `LETITEDIT_FONT_DIRS` to
`<root>/fonts/library` (`app/../fonts/library`) when it is unset and that folder exists.

## The tools root

The editor finds the letitedit root (the folder holding `bridge/letitedit_mcp.py`, `chat/`, `instances/`, `appdata/`)
as on Windows (`src/src/letitedit/airoot.h`): `LETITEDIT_ROOT` when it names such a folder, else the real editor
program's folder or one of the two above it. On Linux the real program is `app/bin/letitedit`, so an install laid out
as `<root>/app/bin/letitedit` finds `<root>` (two levels up). The last fallback, `C:/LetItEdit`, means nothing on Linux:
a package must keep the `<root>/app/` layout or set `LETITEDIT_ROOT`. The editor puts the root it found into
`LETITEDIT_ROOT` for every process it starts.

## The editor's bridge

The same newline-delimited JSON requests as on Windows (`{"id": 1, "method": "ping"}` and the rest), over Qt's local
socket. On Linux that is a Unix socket file, `QDir::tempPath()/<name>` (normally `/tmp/letitedit-bridge` for the main
window, `/tmp/letitedit-<instance>` for an instance named by `LETITEDIT_INSTANCE`), readable only by the user.
`<root>/instances/<instance>/editor.json` names it: `pipe` is the name (as on Windows), and on Linux only, `socket` is
the socket file's full path; connect to `socket`. A socket file left by a crashed editor is removed by the next editor
of that instance (it holds the instance's lock first). Python: `socket.socket(socket.AF_UNIX)`, `.connect(path)`.

## Not built yet or different on Linux (T390)

- The AI terminal ("program screen") is Windows-only (ConPTY); on Linux the chat panel's bubbles are the way.
- whisper.cpp is built without its Vulkan backend (CPU and OpenBLAS); FFmpeg without Vulkan (as on Windows).
- The Windows-only parts (Direct3D preview, the live code overlay, WebView2, the off-screen test windows) are not
  in the Linux build; test windows on Linux run under a virtual display (`QT_QPA_PLATFORM=offscreen` or Xvfb).
