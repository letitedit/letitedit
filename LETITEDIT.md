# Inside letitedit

letitedit combines a Shotcut-based video editor, tools your AI can call, and editing skills. AI edits land on an
editable timeline, with one Undo per change. You can edit by hand, use the chat, or start with **New video**.

This guide uses the paths of the Windows beta `v1.0.0-beta-20261213.1`. For the downloads and release status, see
[README.md](README.md). On Linux the default folder is `~/.local/share/letitedit`, its Python is `env/bin/python`, and
projects are in `~/Documents/letitedit/Projects`. There are 89 tools and 18 Looks on both systems.

## In your installation

The default folder is `%LOCALAPPDATA%\Programs\letitedit`; you can choose another folder during setup. Paths below
are relative to that folder.

| Path | What it contains |
|---|---|
| `app/` | The editor, MLT playback/export engine and FFmpeg |
| `bridge/letitedit_mcp.py` | The MCP server, using standard input and output |
| `bridge/letitedit_ai.py` | Python access to the same video tools |
| `bridge/letitedit_studio.py` | Studio CLI for jobs described in JSON |
| `env/Scripts/python.exe` | The installation's Python environment |
| `skills/`, `looks/` | Editing instructions, Look recipes and drawing Themes |
| `assets/`, `fonts/`, `platforms/` | Asset index, fonts and export profiles |
| `motion/`, `vfx/`, `creator/`, `written-music/` | Motion graphics, effects, scenes and music code |

Projects normally live in `Documents\letitedit\Projects`, personal Looks in `Documents\letitedit\My Looks`.
Your source footage stays where you put it.

## What runs where

Bring a signed-in Claude Code, Codex or Antigravity and your own AI plan. The AI uses its provider's service;
speech recognition, media analysis, effects and rendering use your PC. Windows setup starts
downloading what a first video needs in the background; other free local models and their environments download when a
feature first needs them. Performance depends on your hardware and the feature. Without an NVIDIA card of
at least 6 GB, speech recognition is English only and slower; below 8 GB your AI looks at frames itself. The local music model runs on the
processor with about 9 GB of free memory, and only when you ask for AI-made music.

**Learn sharing is on by default.** Saving a learned Look can send its cleaned settings and recipe to letitedit,
with an install identifier and version information. It does not send your footage or reference videos. Use
**Settings > Share learned Looks...** to turn sharing off or remove what you shared.

Motion graphics use your installed Edge or Chrome; without either, motion items fall back to graphics. 3D
effects use Blender: on Windows letitedit downloads its own copy the first time, unless you have one; on Linux and Mac,
install it yourself. Clips from the Internet Archive and Wikimedia Commons need no key;
Pixabay needs your own free key. These are optional features, not requirements for ordinary editing.

## Tools and automation

[GUIDE_V2.md](GUIDE_V2.md) describes the tools and their arguments. `letitedit_timeline_read` returns a YAML edit
script; `letitedit_timeline_apply` applies changes. `letitedit_import` brings FFmpeg scripts, EDL, OTIO and JSON or
Python edit lists onto a timeline; `letitedit_export_edit` writes those edit descriptions back out. Format conversion
has limits: inspect the returned notes and check the result.

The [Studio contract](bridge/letitedit/studio/contract/CONTRACT.md) describes JSON jobs, capabilities and results.
Studio edits run with Claude Code or Codex, without an editor window, on Windows and Linux. `sketch` jobs draw idea
cards and rough clips without an AI. Ask `capabilities` which kinds of job your install runs. Antigravity works in the
Windows app's chat and New video only.

When New video or Studio runs without a window, the AI's own file tools can open only what the job needs. The chat and
Studio's hidden-window fallback don't have that limit. Code the AI writes for
graphics, scenes and edits runs with your own permissions; there is no sandbox for it yet. The [README examples](README.md#3-automate-it) use the installed Windows layout.

## In the source repository

`src/` contains the editor's C++/Qt source. `bridge/` contains the tool server and Python modules; `skills/` the
editing instructions; `release/installer/` the installer scripts. [release/source/BUILD.txt](release/source/BUILD.txt)
explains how the binaries are built.

The GPL source is published with each release: the repository's Source code archives plus the MLT, Windows-only MSYS2 and
Shotcut source files attached to that release. See [LICENSE](LICENSE),
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) and the
[written offer](release/source/WRITTEN-OFFER.txt). Bundled components retain their own licences.
