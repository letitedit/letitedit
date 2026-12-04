letitedit 1.0.0-beta-20261203.1 is a free video editor for creators, built on Shotcut 26.9.27, with your own AI inside: Claude Code, Codex or Antigravity cuts your video on a real timeline that you can open and change, one Undo per step. This is a beta: free for everything, open source (GPL-3), no account needed.

### Download

**[letitedit-Setup-1.0.0-20261203.1.exe](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261203.1/letitedit-Setup-1.0.0-20261203.1.exe)** (579 MB, 64-bit Windows)

SHA-256 `8f86f18cdbc972b22e3bcb5b312a97e5fee454f0f6ee4ac1bc943902c3af2350` (every file's checksum is in `SHA256SUMS.txt` below)

### New since the last Windows beta

- **Three new Looks:** Podcast clip, Kinetic Typography Manifesto, and SaaS / App Launch Teaser. That makes 18.
- **Codex edits without a window.** New video and Studio can now run Codex in the background, as they do with Claude Code. Codex also spends fewer steps waiting for long jobs.
- **Safer unattended edits.** When New video or Studio runs without a window, the AI's own file tools can open only what that edit needs. Sign-in files, keys and browser profiles are refused.
- **Antigravity offers your account's own models,** Gemini 4 Neon by default. It works in the chat and in New video.
- **Better motion in drawn scenes:** moving cameras, 3D layers and scene changes such as whip pans and zooms through a letter.
- **Text layers and text effects use the font you asked for.** If that font can't be found, they use Inter and say so.
- **Free clips without a key.** Your AI can search the Internet Archive and Wikimedia Commons, with each clip's licence and credit shown.
- **Better reviews.** The review can catch a caption word that doesn't match what was said, says problems in plain words, and no longer brings back a note that was already fixed.
- **Easier timeline editing.** Delete and Backspace remove a selected clip and close the gap; Z removes it and leaves the gap. The mouse wheel scrolls panels instead of changing a value by accident.
- **More varied songs.** When songs fit equally well, the song search now lists them from different albums in turn.
- **Clearer stops.** If your AI plan runs out or needs a sign-in, letitedit says so.

### Update from the last beta

Finish any edit, close letitedit, then run the new installer into the same folder. If you chose your own folder, pick it again. **Don't uninstall the last beta first:** its uninstaller deletes finished Studio jobs.

### What you need

- A 64-bit Windows PC (tested on Windows 11 and Windows Server 2025). A graphics card helps but isn't needed (see below).
- About 2 GB of free space for the app, and more for models.
- An internet connection while it installs: it sets up its own Python. Models download when a feature first needs one.
- Your own Claude Code, Codex or Antigravity on that PC, with your own subscription. You pay Anthropic, OpenAI or Google directly; letitedit adds no credits. letitedit is not made by or connected to Anthropic, OpenAI or Google.

### What's inside

One installer instead of a stack to gather and patch yourself: the Shotcut-based editor with MLT, FFmpeg and Qt; local speech to text (Whisper), cut-outs, object tracking, voice, music and stem-splitting models that download from their makers on first use; a motion engine, 316 font families, emoji, icons, sound effects and starter songs; and the tool server your AI uses. Every part with its licence: [What's bundled](https://github.com/letitedit/letitedit#whats-bundled) and `THIRD-PARTY-NOTICES.md`.

Text layers and shake fix use FFmpeg 8.1, a separate GPL-3 program that letitedit downloads once (185 MB) from the FFmpeg-Builds project on GitHub the first time you need it. letitedit checks its SHA-256 before using it.

### First-use downloads

letitedit downloads models from their makers when you first use a feature. It says how big each download is. The main ones, with the Python packages they need:

| Feature | Without an NVIDIA card | With an NVIDIA card |
|---|---|---|
| Speech to text | 1.4 GB, English only | 6 GB or more on the card: 1.5 GB plus 1.9 GB of packages, many languages |
| Shared package set for search, speakers, sound labels and voice separation (each adds its own model, up to 0.6 GB) | 0.4 GB | 3.4 GB |
| Voices (Chatterbox) | 3.0 GB plus 0.4 GB of packages | 3.0 GB plus 2.6 GB of packages |
| A voice copied from a sample (dots.tts) | doesn't run; your AI can use Chatterbox | 4.8 GB plus 3.5 GB of packages |
| Local picture model | doesn't run; your AI looks at the frames | 8 GB card: 8.7 GB |
| Text layers and shake fix | 185 MB | 185 MB |
| AI-made music (ACE-Step 1.5) | doesn't run; your AI writes a score or uses a song | about 10 GB |

Without an NVIDIA card of about 4 GB, person cut-outs are rougher and the night and sharper-zoom fixes use simpler methods. AI-made music needs about 6 GB on the card and a PC with 24 GB of memory. **letitedit makes music with that model only when you ask for AI-made music.**

### Known limits in this beta

- **The first open after a restart is slow.** On a slow PC the window took 20 to 30 seconds to answer. Later opens take 2 to 3 seconds.
- **A finished Short can take an hour or more.** On a small test PC without a graphics card it took over two hours. Leave letitedit open and the PC awake until it finishes. If it stops, **Continue the edit** picks it up.
- **AI-written code isn't sandboxed.** Code your AI writes for graphics, scenes and edits runs with your own permissions.
- **Some edits can read more of your files.** The limit above covers New video and Studio runs without a window. New video runs in the chat instead for Turbo, for a Short and a YouTube video together, for a kind of video you describe yourself, with Antigravity, and when the run without a window can't start. Studio can fall back to a hidden letitedit window. There, the AI's own file tools aren't limited to the job's files.
- **Antigravity uses Google's own connector.** Google's terms say that using other software to reach Antigravity can put an account at risk, and people at Google may read what you send. letitedit shows the details before first use. On a free plan the allowance can run out partway through a video.
- **Type the file extension in "Save somewhere else".** If you leave it out, letitedit adds it after the overwrite question, so a file of that name can be replaced without asking.
- **Caption checks are not complete.** The review may miss a wrong word or a wrong speaker. Watch the video before you post it.
- **Clips from the Internet Archive and Wikimedia Commons can still get a sound claim** on the posting apps, and their search is slow at times.
- **The editing screen is too big for a 1024 x 768 display.** Use a larger one.
- **Don't save projects inside letitedit's install folder.** Uninstalling can remove them. Documents is safe.

### Uninstall keeps your finished work

An ordinary uninstall keeps your settings, finished Studio jobs and New video runs. Projects, videos, music and Looks stored elsewhere stay where they are. It removes the program and its downloaded models. You can choose to remove the kept folders too.

### Windows warns you once

The installer isn't code-signed yet, so Windows shows "Windows protected your PC". Click **More info**, then **Run anyway**.

### Source code

This release's source is the "Source code" archives below (the same as this repository at `v1.0.0-beta-20261203.1`): the tool server, skills and installer scripts at the top, the editor in `src/`. Beside them: `mlt-63218a28-src.tar.gz`, the source of MLT (letitedit's patches to it are in `release/source/mlt-patches/`); `letitedit-1.0.0-beta-20261203.1-msys2-sources.tar`, the source of the MSYS2-built libraries the installer bundles (Qt, x264, x265, SoX, Rubber Band and the rest); and `shotcut-src-26.9.27.txz` (298 MB, SHA-256 `c20cef9e5e23acbbd2ba20a46e53919b923839a7f577584c0f9ec18aefa06576`), Shotcut 26.9.27's own source as Shotcut released it, the source of FFmpeg, frei0r, OpenCV and the other parts Shotcut's build compiled (two with the patches in `release/source/shotcut-patches/`). Where each program file's source is: `release/source/app-binaries-manifest.tsv`. How each part is built: `release/source/BUILD.txt`. The written offer: `release/source/WRITTEN-OFFER.txt`.

letitedit is Copyright (C) 2026 letitedit, free software under the GNU GPL version 3 or later. Every bundled part keeps its own copyright and licence (`THIRD-PARTY-NOTICES.md`, and `src/COPYING` for the editor). Website: https://letitedit.app
