letitedit 1.0.0-beta-20261203.2 for **Linux x86-64** is a free video editor you can use with your own AI.
The Linux package has been tested on Ubuntu 22.04, 24.04 and 26.04, and on Fedora 41.

### Install

1. Download **[letitedit-1.0.0-beta-20261203.2-linux-x86_64.run](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261203.2/letitedit-1.0.0-beta-20261203.2-linux-x86_64.run)** (556 MB).
   To verify it, download the matching `.sha256` file and run `sha256sum -c letitedit-1.0.0-beta-20261203.2-linux-x86_64.run.sha256` in the same folder.
   SHA-256: `dc0764a71ee2e9c20befff13abd13e7dd063a5e636f9369ccfb48abda50cd397`. All release files are also listed in `SHA256SUMS.txt`.
2. Run `sh letitedit-1.0.0-beta-20261203.2-linux-x86_64.run` as your normal user. Allow 4 GB of free space and an internet connection while the installer sets up Python.
3. Open **letitedit** from your app menu or run `letitedit`. The default installation folder is `~/.local/share/letitedit`.

To use another folder, add `--dir <folder>` when installing. To update, run the new package with the same folder.
The installer checks the replacement and keeps your previous version.

### New since the last Linux beta

- **letitedit tells you when a newer Linux beta is out,** with a link to the download page. It downloads nothing itself. The last beta can't do this, so this update is by hand.
- **Easier timeline editing.** Delete and Backspace remove a selected clip and close the gap; Z removes it and leaves the gap. The mouse wheel scrolls panels instead of changing a value by accident.
- **Free clips without a key.** Your AI can search the Internet Archive and Wikimedia Commons, with each clip's licence and credit shown.
- **Better reviews.** The review can catch a caption word that doesn't match what was said, and no longer brings back a note that was already fixed.
- **Less waiting with Codex.** Background Codex edits spend fewer steps waiting for long jobs.
- **More varied songs.** When songs fit equally well, the song search now lists them from different albums in turn.
- **Clearer stops.** If your AI plan runs out or needs a sign-in, letitedit says so.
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
| AI-made music (ACE-Step 1.5) | doesn't run; your AI writes a score or uses a song | about 10 GB |

Text layers need no download on Linux. Without an NVIDIA card of about 4 GB, person cut-outs are rougher and the night and sharper-zoom fixes use simpler methods. AI-made music needs about 6 GB on the card and a PC with 24 GB of memory. **letitedit makes music with that model only when you ask for AI-made music.**

### Known limits in this beta

- **The first open after a restart is slow.** On a slow Windows test PC the window took 20 to 30 seconds to answer. Linux was not measured.
- **A finished Short can take an hour or more.** One 12-second test Short took 52 minutes. Leave letitedit open and the PC awake until it finishes. If it stops, **Continue the edit** picks it up.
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
[letitedit-1.0.0-beta-20261203.2-linux-ubuntu-sources.tar](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261203.2/letitedit-1.0.0-beta-20261203.2-linux-ubuntu-sources.tar).
The sources of the engine built for this package (FFmpeg, OpenCV, x264, x265, MLT with Glaxnimate and the other parts),
with the MLT patches and build scripts, are attached in one file:
[letitedit-1.0.0-beta-20261203.2-linux-engine-sources.tar](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261203.2/letitedit-1.0.0-beta-20261203.2-linux-engine-sources.tar).
Qt and the other shared libraries and plugins each have a version, licence and source link in the inventory.
For libvips the links are libvips and the repository that packages it, not each part built into it.
[LINUX-SOURCES.txt](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261203.2/LINUX-SOURCES.txt)

Copyright (C) 2026 letitedit. letitedit is GPL version 3 or later. Bundled components retain their licences.
