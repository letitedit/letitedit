letitedit 1.0.0-beta-20261212.2 for **Linux x86-64** is a free video editor you can use with your own AI.
The Linux package has been tested on Ubuntu 22.04, 24.04 and 26.04, and on Fedora 41.

### Install

1. Download **[letitedit-1.0.0-beta-20261212.2-linux-x86_64.run](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261212.2/letitedit-1.0.0-beta-20261212.2-linux-x86_64.run)** (556 MB).
   To verify it, download the matching `.sha256` file and run `sha256sum -c letitedit-1.0.0-beta-20261212.2-linux-x86_64.run.sha256` in the same folder.
   SHA-256: `e57e76646da7402b73901eeaa6d42a4c8a825754760341f1189c90ec2545661d`. All release files are also listed in `SHA256SUMS.txt`.
2. Run `sh letitedit-1.0.0-beta-20261212.2-linux-x86_64.run` as your normal user. Allow 4 GB of free space and an internet connection while the installer sets up Python.
3. Open **letitedit** from your app menu or run `letitedit`. The default installation folder is `~/.local/share/letitedit`.

To use another folder, add `--dir <folder>` when installing. To update, run the new package with the same folder.
The installer checks the replacement and keeps your previous version.

### New since the last Linux beta

- **Your PC can make music now, with no graphics card.** Ask for AI-made music and letitedit runs ACE-Step 1.5 on the processor: about 4 to 9 minutes for 30 seconds of music on a PC with 16 GB of memory, after a one-time 5.8 GB download. It says how long it will take before it starts. If the processor or the free memory can't do it, your AI uses a song or writes a score instead and says why.
- **Facts from the web.** When a video needs facts (a place, a product, a date), the planning AI and the chat can look them up and keep where each one came from.
- **Connect Your AI is simpler:** one card per AI, and each card's list of models updates itself.
- **Cleaner endings.** New video no longer ends on a split second of another shot.
- **Library sounds, icons, emoji and songs keep their licence and credit** in an installed copy.
- **Object and face tracking works on a fresh install.** It downloads its small model (38 MB) the first time.
- **Dubbing works from a long install path** (a long user name or a folder you chose).
- The same 18 Looks as the Windows beta.

### First-use downloads

letitedit downloads models from their makers when you first use a feature. It says how big each download is. The main ones, with the Python packages they need:

| Feature | Without an NVIDIA card | With an NVIDIA card (not tested on Linux yet) |
|---|---|---|
| Speech to text | 1.4 GB, English only | 6 GB or more on the card: 1.5 GB plus 2.9 GB of packages, many languages |
| Shared package set for search, speakers, sound labels and voice separation (each adds its own model, up to 0.6 GB) | 0.4 GB | 3.9 GB |
| Voices (Chatterbox) | 3.0 GB plus 0.4 GB of packages | 3.0 GB plus 3.1 GB of packages |
| A voice copied from a sample (dots.tts) | doesn't run; your AI can use Chatterbox | 4.8 GB plus 4.2 GB of packages |
| Local picture model | doesn't run; your AI looks at the frames | 8 GB card: 8.7 GB |
| AI-made music (ACE-Step 1.5) | 5.8 GB, on the processor: about 4 to 9 minutes per 30 s of music | the same: 5.8 GB, on the processor |

Text layers need no download on Linux. Without an NVIDIA card of about 4 GB, person cut-outs are rougher and the night and sharper-zoom fixes use simpler methods. AI-made music runs on the processor and needs about 9 GB of free memory while it runs. **letitedit makes music with that model only when you ask for AI-made music.**

### Known limits in this beta

- **The first open after a restart is slow.** On a slow Windows test PC the window took 20 to 30 seconds to answer. Linux was not measured.
- **A finished Short can take an hour or more.** One 12-second test Short took 52 minutes. Leave letitedit open and the PC awake until it finishes. If it stops, **Continue the edit** picks it up.
- **New video runs in the chat on a default install.** letitedit tells you it is making the video in this window instead, and carries on. That way skips the separate web research step (the chat can still look facts up), some of the checks between stages, and carrying on by itself after a stop. A fix is planned.
- **Check that you got the finished video.** If your AI reaches its limit or stops early near the end, letitedit can say it is done without a final video, or hand over the rough cut. Watch it before you post it, and use **Continue the edit** if it isn't finished.
- **After you change the volume or an effect on a whole track, check the next export.** It can keep the old sound or picture.
- **AI-written code isn't sandboxed.** Code your AI writes for graphics, scenes and edits runs with your own permissions. A system sandbox for it is planned.
- **Some edits can read more of your files.** When New video or Studio runs without a window, the AI's own file tools can open only what that edit needs. New video runs in the chat instead for Turbo, for a Short and a YouTube video together, for a kind of video you describe yourself, and when the run without a window can't start. Studio can fall back to a hidden letitedit window. There, the AI's own file tools aren't limited to the job's files.
- **Type the file extension in "Save somewhere else".** If you leave it out, letitedit adds it after the overwrite question, so a file of that name can be replaced without asking.
- **Caption checks are not complete.** The review may miss a wrong word or a wrong speaker. Watch the video before you post it.
- **Clips from the Internet Archive and Wikimedia Commons can still get a sound claim** on the posting apps, and their search is slow at times.
- **Antigravity isn't available on Linux yet.** Use Claude Code or Codex for the chat and New video.
- **Shake fix uses a simpler method** than on Windows.
- **NVIDIA cards are untested on Linux.** The models were tested on the processor. That includes AI-made music.

### Uninstall keeps your finished work

Run `uninstall.sh` in the install folder. It keeps your settings, finished Studio jobs, New video runs and files you added there. It removes the program and its downloaded models. Add `--all` to remove the kept folders and settings too.

### Source

The tag's Source code archives include the editor, tools, Linux build scripts and MLT patches. The attached
`mlt-63218a28-src.tar.gz` contains the MLT source. `shotcut-src-26.9.27.txz` is Shotcut's upstream source distribution.
See `release/source/BUILD.txt` and `release/source/WRITTEN-OFFER.txt` for build and source details.
The Ubuntu source packages of the libraries taken from Ubuntu are attached in one file:
[letitedit-1.0.0-beta-20261212.2-linux-ubuntu-sources.tar](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261212.2/letitedit-1.0.0-beta-20261212.2-linux-ubuntu-sources.tar).
The sources of the engine built for this package (FFmpeg, OpenCV, x264, x265, MLT with Glaxnimate and the other parts),
with the MLT patches and build scripts, are attached in one file:
[letitedit-1.0.0-beta-20261212.2-linux-engine-sources.tar](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261212.2/letitedit-1.0.0-beta-20261212.2-linux-engine-sources.tar).
Qt and the other shared libraries and plugins each have a version, licence and source link in the inventory.
For libvips the links are libvips and the repository that packages it, not each part built into it.
[LINUX-SOURCES.txt](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261212.2/LINUX-SOURCES.txt)

Copyright (C) 2026 letitedit. letitedit is GPL version 3 or later. Bundled components retain their licences.
