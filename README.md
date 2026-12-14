<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="src/icons/letitedit/letitedit_logo_dark-bg.svg">
    <img src="src/icons/letitedit/letitedit_logo.svg" alt="letitedit" width="340">
  </picture>
</p>

<h3 align="center">Your AI edits. You edit. Same timeline.</h3>

<p align="center">
  A free, open-source video editor built on Shotcut. Bring your own AI, make a video together,
  and change any cut, caption or track by hand. Each AI change is one Undo step.
</p>

<p align="center">
  <img src=".github/media/badge-licence.svg" alt="licence: GPL-3.0">
  <img src=".github/media/badge-platform.svg" alt="Windows and Linux: beta">
  <img src=".github/media/badge-price.svg" alt="free: bring your own AI">
</p>

<p align="center">
  <a href="https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261213.1/letitedit-Setup-1.0.0-20261213.1.exe"><b>&#11015;&nbsp; Download for Windows</b></a>
  &nbsp;&middot;&nbsp; letitedit 1.0.0-beta-20261213.1, 579 MB
  &nbsp;&middot;&nbsp; <a href="https://github.com/letitedit/letitedit/releases/tag/v1.0.0-beta-20261213.1">release notes and checksums</a>
  &nbsp;&middot;&nbsp; <a href="https://letitedit.app">letitedit.app</a>
</p>

## Install on Linux

Download [letitedit for Linux x86-64 (v1.0.0-beta-20261212.2)](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261212.2/letitedit-1.0.0-beta-20261212.2-linux-x86_64.run). In the download folder, run `sh letitedit-1.0.0-beta-20261212.2-linux-x86_64.run`.
Open **letitedit** from the app menu. The installer uses `~/.local/share/letitedit` and runs as your own user.
To update, run the new package with the same install folder.

You need a 64-bit Intel or AMD desktop, 4 GB of free space and internet access for the Python tools.
The package has been tested on Ubuntu 22.04, 24.04 and 26.04, and on Fedora 41.

## Install on Mac

Download [letitedit for Mac with Apple chips (v1.0.0-beta-20261212.1)](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261212.1/letitedit-1.0.0-beta-20261212.1-macos-arm64.dmg) (if Safari asks whether to allow downloads, click
**Allow**). Open it, drag **letitedit** onto **Applications**, then eject the letitedit disk (while it is open,
**Open Anyway** can keep failing). This beta isn't signed by Apple yet, so the first open from Applications needs one
confirmation:

- **macOS 15 and newer:** open letitedit. At "letitedit" Not Opened, click **Done**. Open **System Settings >
  Privacy & Security**, scroll down to "letitedit" was blocked to protect your Mac, and click **Open Anyway**. Click
  **Open Anyway** again, then enter your Mac's password and click **OK**.
- **macOS 14:** Control-click letitedit in Applications and choose **Open**. If the message has only **OK**, click it
  and do it once more. When the message has an **Open** button, click **Open**.

You need a Mac with an Apple chip (M1 or newer), macOS 14 or newer, about 2 GB of free space and internet access the
first time it opens. To update, drag the new version onto Applications and choose **Replace**. macOS asks once more,
the same way.

<p align="center">
  <img src=".github/media/finished-short.jpg" alt="Six frames from a Short made in letitedit: word-pop captions, emoji and a drawn explainer scene" width="820">
  <br><sub>Frames from a Short letitedit made from a folder of phone clips, in the Word-pop Look.</sub>
</p>

<p align="center">
  <img src=".github/media/editor-timeline.png" alt="The editor with a finished Short: player, timeline, captions track and the AI panel" width="820">
</p>

## What you can make

letitedit offers **18 approved Looks** on Windows and Linux, with drawing Themes as a separate choice:

- **Shorts and Reels:** Clean, You + Visuals On Top, Word-pop talking head and Storytime.
- **Two-person conversations:** Podcast clip.
- **DIY and maker tutorials:** Step by step, with the work shown as you explain it.
- **UGC product ads:** Product ad (UGC).
- **Music-led edits and lists:** Beat-synced montage and Faceless list.
- **Long-form explainers and talking heads:** Big Letters Behind You, Scenes Behind You and Big words with mood cutaways.
- **Videos without filmed clips:** Flat Explainer (`flat-explainer`), Drawn Story (`drawn-story`), Drawn video,
  Kinetic Typography Manifesto, SaaS / App Launch Teaser, and Filmed scrapbook (`filmed-scrapbook`, using your own
  pictures).

## Three ways to use it

### 1. Edit together in the app

Connect **Claude Code, Codex or Antigravity** (Claude Code or Codex on Linux), then ask the chat to find a moment, tighten a cut, add captions or
change the music. The AI works on the same timeline you do. Trim, rearrange and undo by hand whenever you want.

### 2. Start with New video

Choose your clips, pick a Look or let the AI choose, and describe what you want. New video guides the AI through
logging, planning, cutting, sound, captions and export checks. On an ordinary PC a finished Short can take an hour or
more. **Learn** can build a personal Look from reference videos. You still get an editable project as well as the export.

<p align="center">
  <img src=".github/media/pick-a-look.png" alt="New video: pick a Look or let the AI choose" width="820">
</p>

### 3. Automate it

Call the video tools from an MCP client, Python or another program. These examples use the **installed Windows
app**, after setup has finished, in the default install folder. If you chose another folder, use it instead.
On Linux the default folder is `~/.local/share/letitedit` and its Python is `env/bin/python`; the commands are the same.
The tools work on project files without opening the editor. Studio runs AI edits with **Claude Code or Codex** without
an editor window, on Windows and Linux. Antigravity works in the Windows app only, not in Studio.

**MCP server** — launch this command from a client that speaks MCP over standard input/output:

```powershell
$install = "$env:LOCALAPPDATA\Programs\letitedit"
Set-Location $install
& .\env\Scripts\python.exe .\bridge\letitedit_mcp.py
```

**Python** — from that install folder, start `env\Scripts\python.exe` and call the same tools:

```python
import sys; sys.path.insert(0, "bridge")
import letitedit_ai as video
print(video.tool("letitedit_guide"))
```

**Studio CLI** — from that folder, inspect capabilities, then validate and run your prepared JSON job:

```powershell
& .\env\Scripts\python.exe .\bridge\letitedit_studio.py capabilities
& .\env\Scripts\python.exe .\bridge\letitedit_studio.py validate .\my-job\job.json
& .\env\Scripts\python.exe .\bridge\letitedit_studio.py run .\my-job\job.json
```

Job schemas, examples and result files are documented in the
[Studio contract](bridge/letitedit/studio/contract/CONTRACT.md). Prepare a valid job first and check its reported
capabilities.

`letitedit_timeline_read` returns the timeline as a YAML edit script, and `letitedit_timeline_apply` applies changes
as one undoable step. Bring an existing edit with `letitedit_import`, or write it back out with
`letitedit_export_edit`: **FFmpeg scripts, CMX3600 EDL, OpenTimelineIO (OTIO), JSON and Python edit lists**.
Conversion has limits; check the returned notes and the resulting timeline. Arguments and formats:
[tool guide](GUIDE_V2.md).

## Before you download / What runs where

- **Your AI plan:** bring a signed-in Claude Code, Codex or Antigravity. The AI talks to its provider under your
  own plan and limits. letitedit adds no AI credits and needs no letitedit account.
- **Your PC:** speech recognition, media analysis, effects and rendering use local software and free models.
  Windows setup starts downloading what a first video needs (about 2.4 GB) in the background. Other models and their
  environments download on first use; some are several GB, and the release
  notes list the main sizes. Speed depends on your
  hardware and the feature. This is not a promise that every feature works offline.
- **Learn sharing is on by default.** Saving a learned Look can send its cleaned settings and recipe to letitedit,
  plus an install identifier and version information. Your footage and reference videos are not sent. Turn it off
  or remove what you shared in **Settings > Share learned Looks...**.
- **Graphics card:** none is needed. Without an NVIDIA card of at least 6 GB, speech recognition is English only and slower.
  Below 8 GB your AI looks at frames itself because the local picture model doesn't run. Below about 4 GB, person
  cut-outs are rougher, and the night and sharper-zoom fixes use simpler methods. Making music with a local model runs on the processor
  (about 4 to 9 minutes per 30 seconds of music) and needs about 9 GB of free memory. letitedit uses that model only when you ask for AI-made music.
  Your AI can write a score on any PC, or use the bundled songs.
- **Optional extras:** motion graphics use your installed Edge or Chrome, with a graphics fallback without either.
  3D effects use Blender: on Windows letitedit downloads its own copy (380 MB) the first time, unless you have one;
  on Linux and Mac, install Blender 4.5 or newer yourself. Public-domain and openly licensed clips from
  the Internet Archive and Wikimedia Commons need no key (some need a credit); Pixabay needs your own free key.
  These extras are not needed for ordinary editing.
- **Linux:** motion graphics need Chrome, Chromium or Edge installed; without one, motion items fall back to graphics.
  Antigravity isn't available there yet.
- **AI-written code:** on both systems, code your AI writes for graphics, scenes and edits runs with your own
  permissions. It isn't sandboxed yet.
- **Windows warning:** the installer is unsigned. Windows may show "Windows protected your PC". If you choose to
  proceed, select **More info**, then **Run anyway**.

## Release status

The Windows download is **`v1.0.0-beta-20261213.1`**. Linux package availability is listed below. Both are betas.

| Capability | Available now | Not yet |
|---|---|---|
| Windows editor, chat and New video | Available; Claude Code, Codex or Antigravity | A code-signed installer |
| Linux package (x86-64) | Available in [v1.0.0-beta-20261212.2](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261212.2/letitedit-1.0.0-beta-20261212.2-linux-x86_64.run) | Antigravity |
| Mac package (Apple chips, macOS 14 or newer) | Available in [v1.0.0-beta-20261212.1](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261212.1/letitedit-1.0.0-beta-20261212.1-macos-arm64.dmg) | Antigravity, an Apple-signed app |
| Looks | 18 on Windows and Linux, plus the ones you learn | |
| MCP, Python tools and Studio CLI | Available on Windows and Linux; AI edits without a window use Claude Code or Codex | Antigravity without a window |
| Sandbox for AI-written code | Not in this beta | Planned |

## What's bundled

letitedit puts together a long stack of open-source software that you would otherwise gather, patch and keep working
yourself. Everything below ships in the installer or downloads from its maker the first time a feature needs it.
Every part keeps its own licence; the full list with versions, copyright holders and sources is
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

<details>
<summary>Engines, models, graphics, audio, fonts and runtimes</summary>

### Editing and rendering engine (in the installer)

| Part | What it does for you | Licence |
|---|---|---|
| letitedit editor, based on Shotcut 26.9.27 | The window: player, timeline, panels and the AI chat | GPL-3.0-or-later |
| MLT 7.41.0, patched by letitedit | Plays and exports edits; patched text modules and framework | LGPL-2.1-or-later, GPL modules |
| FFmpeg 9.0 | Reads and writes video and audio formats | GPL-3.0 (as built) |
| x264, x265 | H.264 and HEVC video | GPL-2.0-or-later |
| libvpx, aom, dav1d, SVT-AV1, Opus, Vorbis | VP9, AV1, Opus and Vorbis | BSD |
| Qt 6.11 | The interface toolkit | LGPL-3.0 |
| frei0r, Movit, Rubber Band, vid.stab, SoX, LADSPA SWH, bigsh0t | Video effects, GPU filters, time stretching, stabilising, audio filters, 360° video | GPL-2.0-or-later, LGPL |
| OpenCV | Picture analysis inside the engine | Apache-2.0 |
| whisper.cpp 1.8 | Speech to text inside the editor | MIT |
| Glaxnimate 0.5 | Animated vector titles | GPL-3.0 |
| Lottie elements, Noto animated emoji | Ready-made animated titles, transitions and emoji | Lottie Simple License; CC BY 4.0 (a video using them owes a credit) |
| Mesa llvmpipe, Microsoft WebView2 loader | Drawing without a graphics driver; the in-app web panels | MIT; BSD-3-Clause |

The Windows installer bundles about fifty more libraries (ICU, cairo, FreeType, HarfBuzz, SDL2 and others): each program file's origin
is in [release/source/app-binaries-manifest.tsv](release/source/app-binaries-manifest.tsv).

### Local AI and media models (downloaded on first use)

| Model | What it does for you | Licence |
|---|---|---|
| Whisper large-v3-turbo; faster-whisper medium.en and tiny.en; whisper.cpp base.en | Multilingual and English speech to text, with word times | MIT |
| Qwen3.5-4B (vision) | Looks at your footage to describe and find moments | Apache-2.0 |
| CLIP ViT-B-32; BAAI bge-small-en-v1.5 | Searching pictures and text by meaning | MIT |
| CLAP; PANNs Cnn14 | Naming the sounds in a clip | Apache-2.0; CC BY 4.0 |
| SpeechBrain ECAPA | Telling speakers apart | Apache-2.0 |
| Demucs htdemucs; DBS-TIGER-DnR | Splitting voice, music and effects | MIT; Apache-2.0 |
| DeepFilterNet | Cleaning up a noisy voice | MIT or Apache-2.0 |
| Beat This! (in the installer) | Finding the beat, to cut music on it | MIT |
| Kokoro-82M; Chatterbox; dots.tts-soar | Voiceovers and dubbing on your PC | Apache-2.0; MIT; Apache-2.0 |
| ACE-Step 1.5, run by audio.cpp | Making music when you ask for it (downloaded on first use) | MIT; audio.cpp Apache-2.0 |
| BiRefNet-lite; MODNet | Cutting a person or object out of the background | MIT; Apache-2.0 |
| SAM 2 Tiny; OpenCV Zoo YuNet, SFace, VitTrack | Following an object or a face through a shot | Apache-2.0; MIT, Apache-2.0 |
| LaMa; Depth Anything V2 Small | Removing objects and depth for effects | Apache-2.0 |
| Real-ESRGAN; SCUNet | Upscaling and denoising | BSD-3-Clause; Apache-2.0 |
| FFmpeg 8.1 with vid.stab and libass (Windows) | Stabilising shaky footage and drawing text layers | GPL-3.0 |
| Blender 4.5 (Windows, when you don't have one) | 3D titles and effects, run as a separate program | GPL-3.0-or-later |
| GeoNames; Natural Earth | Place names and maps | CC BY 4.0 (credit needed); public domain |

### Motion, graphics, audio and fonts (in the installer)

| Part | What it does for you | Licence |
|---|---|---|
| HyperFrames 0.8 and its npm packages | Motion clips and animated scenes, drawn with your PC's own Edge or Chrome | Apache-2.0; MIT, ISC, BSD |
| anidoodle's music engine and drawing code | Music written as a score for your cut; hand-drawn styles for scenes | Apache-2.0 |
| 316 font families from Google Fonts, plus other Google Fonts families on demand | Captions and titles | SIL OFL-1.1, Apache-2.0, Ubuntu Font Licence |
| Microsoft Fluent Emoji; Tabler Icons | Emoji and icons for pop-ups and graphics | MIT |
| About 800 sound effects and 32 starter songs | Whooshes, hits and music you can use anywhere | CC0 / public domain |

### Runtimes and tooling

| Part | What it does for you | Licence |
|---|---|---|
| letitedit's tool server and skills | The tools and editing know-how your AI uses, over the Model Context Protocol | GPL-3.0-or-later |
| Python 3.14 and uv (set up by the installer) | Runs the tool server in its own copy of Python, apart from yours | PSF-2.0; MIT or Apache-2.0 |
| MCP Python SDK, NumPy, SciPy, Pillow, ONNX Runtime, CTranslate2, PyAV and about 70 more | The tool server's building blocks | MIT, BSD, Apache-2.0 (PyAV bundles GPL FFmpeg) |
| espeak-ng with phonemizer; Praat via Parselmouth | Pronunciation for voices; pitch for speech timing | GPL-3.0; GPL-3.0-or-later |
| PyTorch, Transformers, Diffusers and friends (on first use) | The environments the larger models run in | BSD-3-Clause, Apache-2.0, MIT |
| Node.js | Runs the motion engine and the music writer | MIT |
| yt-dlp (on first use) | Fetches a reference video from a link you give | Unlicense |
| Microsoft Visual C++ Redistributable (only if Windows lacks it) | The C++ runtime some packages need | Microsoft's licence terms |

On a PC with an NVIDIA graphics card, the model environments also bring NVIDIA's CUDA libraries, under NVIDIA's own licence.

</details>

## What's in this repository

Each release is one commit and one tag of its whole source.

| Path | What |
|---|---|
| `src/` | The editor: Shotcut 26.9.27 with letitedit's changes (C++ and Qt 6) |
| `bridge/` | The tool server the AI uses (`letitedit_mcp.py`) and its Python modules |
| `skills/` | The editing skills the AI reads |
| `looks/`, `motion/`, `vfx/`, `creator/`, `written-music/` | Looks, motion and effects code, and written music |
| `fonts/`, `platforms/`, `assets/` | The bundled fonts, platform profiles and the asset index |
| `codex/`, `chat/` | The Codex plugin and the editor's chat panel |
| `release/` | The installer's scripts (`release/installer/`) and the source notes (`release/source/`) |
| `.github/` | How a release is published: a workflow on GitHub's own runners |

[LETITEDIT.md](LETITEDIT.md) explains the installation and source layout; [GUIDE_V2.md](GUIDE_V2.md) is the tool guide. [Build instructions for this tag](release/source/BUILD.txt) describe its binaries. Windows uses `build.ps1` and
`release/installer/build.ps1`. The Linux build and packaging scripts are in `release/linux/`.

## Community

Questions and things you made: [Discussions](https://github.com/letitedit/letitedit/discussions). Bugs and Look ideas:
[Issues](https://github.com/letitedit/letitedit/issues/new/choose). Small bugfixes are welcome too: [CONTRIBUTING.md](CONTRIBUTING.md).
For Mac news, join the e-mail list on [letitedit.app](https://letitedit.app/#join).

Chat with other creators on [Discord](https://discord.gg/XunSm28cjF).

## Licence

letitedit is Copyright (C) 2026 letitedit, free software under the GNU GPL version 3 or later ([LICENSE](LICENSE)).
Every bundled part keeps its own copyright and licence: [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md), and
[src/COPYING](src/COPYING) for the editor. Source code is available in each tag's archives and the MLT and Shotcut source files attached to each release.
Windows releases also include MSYS2 sources; the written offer is
[release/source/WRITTEN-OFFER.txt](release/source/WRITTEN-OFFER.txt).

letitedit is an independent project, not made by or connected to Anthropic, OpenAI, Google or Meltytech. Contact:
teamletitedit@gmail.com
