letitedit 1.0.0-beta-20261213.1 is a free video editor for creators, built on Shotcut 26.9.27, with your own AI inside: Claude Code, Codex or Antigravity cuts your video on a real timeline that you can open and change, one Undo per step. This is a beta: free for everything, open source (GPL-3), no account needed.

### Download

**[letitedit-Setup-1.0.0-20261213.1.exe](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261213.1/letitedit-Setup-1.0.0-20261213.1.exe)** (579 MB, 64-bit Windows)

SHA-256 `c2c6000877702003c77439a695fcaf23c34924259e540bea814a175dc56fa2cd` (every file's checksum is in `SHA256SUMS.txt` below)

**Setup no longer goes into a folder that holds your own files.** It takes the suggested folder, a new or empty one, or the one letitedit is already in. Earlier Windows betas took any folder. They replaced a folder named `env` in it, and their uninstaller deleted the folders `env`, `envs`, `python`, `cache`, `jobs`, `instances` and `temp` there, even if they were yours.

**Did you install an earlier beta into a folder with your own files? Don't uninstall yet.** Every version's uninstaller, this one's too, still deletes the folders with those names. Move your own files out first. Updating into the same folder is safe: of those folders it replaces only `env`, where letitedit keeps its Python tools.

### New since the last Windows beta

- **New video finishes the job.** It counts as done only when the full-size video is exported and that same file has been reviewed, never on a rough cut. letitedit no longer refuses its own save partway through, which could end a video before its export. **Continue the edit** now also works after an interrupted review or a failed export. (Turbo still skips the full review.)
- **Exports match your last change.** After you changed the volume or an effect on a whole track, the next export could keep the old sound or picture. Fixed. Exporting an unchanged video again is now a quick copy.
- **Two crashes fixed:** **Remove pauses** on a long recording, and pressing Ctrl+Z again during a slow Undo.
- **Your own edits are safer beside the AI's.** The AI waits while an Undo or another long task runs. Before it changes or undoes something in the open window, letitedit checks whether you changed the timeline in the meantime.
- **Put a post on screen.** Give the chat a link to a public X post, a Reddit post or a news article. letitedit makes a picture of the real one, and your AI places it, highlights lines and moves it in time with what you say.
- **More works without a graphics card.** Following an object, erasing one, replacing the sky and 3D titles now run on the processor. They are slow there (following an object takes about 50 seconds for each second of footage), and the first use downloads what is missing, up to 380 MB each.
- **Setup gets your first video's models ready.** It downloads them (about 2.4 GB) in the background while you start.
- **Easier on PCs with 16 GB of memory.** letitedit's own AI models give their memory back about a minute after a job, instead of ten.
- **Setup's buttons always show.** On a PC without an NVIDIA card, **Back** and **Set up** were hidden on the third page until you made the window bigger.
- **Fewer surprises at the start.** The clips you ticked stay ticked when you cancel New video and come back, and a folder with nothing to edit says so.

### Update from the last beta

Finish any edit, close letitedit, then run the new installer into the same folder. If you chose your own folder, pick it again. **Don't uninstall first.** You could lose files if letitedit's folder also holds your own (see Download above), or if you still have the first beta (26 November), whose uninstaller also deletes finished Studio jobs and New video runs. After this update, an ordinary uninstall keeps those jobs and runs.

### What you need

- A 64-bit Windows PC (tested on Windows 11 and Windows Server 2025). A graphics card helps but isn't needed (see below).
- About 2 GB of free space for the app, and more for models.
- An internet connection while it installs: it sets up its own Python. Models download when a feature first needs one.
- Your own Claude Code, Codex or Antigravity on that PC, with your own subscription. You pay Anthropic, OpenAI or Google directly; letitedit adds no credits. letitedit is not made by or connected to Anthropic, OpenAI or Google.

### What's inside

One installer instead of a stack to gather and patch yourself: the Shotcut-based editor with MLT, FFmpeg and Qt; local speech to text (Whisper), cut-outs, object tracking, voice, music and stem-splitting models that download from their makers on first use; a motion engine, 316 font families, emoji, icons, sound effects and starter songs; and the tool server your AI uses. Every part with its licence: [What's bundled](https://github.com/letitedit/letitedit#whats-bundled) and `THIRD-PARTY-NOTICES.md`.

Text layers and shake fix use FFmpeg 8.1, a separate GPL-3 program that letitedit downloads once (185 MB) from the FFmpeg-Builds project on GitHub the first time you need it. letitedit checks its SHA-256 before using it.

### First-use downloads

Setup starts downloading what a first video needs in the background. Every other model comes from its maker when you first use a feature that needs it. letitedit says how big each download is. The main ones, with the Python packages they need:

| Feature | Without an NVIDIA card | With an NVIDIA card |
|---|---|---|
| Speech to text | 1.4 GB, English only | 6 GB or more on the card: 1.5 GB plus 1.9 GB of packages, many languages |
| Shared package set for search, speakers, sound labels and voice separation (each adds its own model, up to 0.6 GB) | 0.4 GB | 3.4 GB |
| Voices (Chatterbox) | 3.0 GB plus 0.4 GB of packages | 3.0 GB plus 2.6 GB of packages |
| A voice copied from a sample (dots.tts) | doesn't run; your AI can use Chatterbox | 4.8 GB plus 3.5 GB of packages |
| Local picture model | doesn't run; your AI looks at the frames | 8 GB card: 8.7 GB |
| Text layers and shake fix | 185 MB | 185 MB |
| AI-made music (ACE-Step 1.5) | 5.8 GB, on the processor: about 4 to 9 minutes per 30 s of music | the same: 5.8 GB, on the processor |

Without an NVIDIA card of about 4 GB, person cut-outs are rougher and the night and sharper-zoom fixes use simpler methods. AI-made music runs on the processor and needs about 9 GB of free memory while it runs. **letitedit makes music with that model only when you ask for AI-made music.**

### Known limits in this beta

- **The first open after a restart is slow.** On a slow PC the window took 20 to 30 seconds to answer. Later opens take 2 to 3 seconds.
- **A finished Short can take an hour or more.** On small test PCs without a graphics card it took from 45 minutes to four hours. Leave letitedit open and the PC awake until it finishes. If it stops, **Continue the edit** picks it up.
- **An edit can still stop early,** for example when your AI plan reaches its limit. letitedit then says your video stopped before it was finished. Press **Continue the edit**.
- **Finished doesn't always mean ready to post.** The review can end with things it would still change, and it lists them. Watch the video before you post it.
- **Save your project when a video is ready.** When New video runs in the chat, the finished edit is open in letitedit but not saved yet. Press **Ctrl+S**, or choose **Yes** when letitedit asks as you close it. With **No** the project goes back to an earlier cut; the exported video stays.
- **Don't open and save a project while your AI is working on it without a window.** If you save just as the AI writes the same file, your save can be lost. Wait until it finishes, or have the project open in letitedit before you ask.
- **Effects drawn from the sound** (a waveform or a spectrum) show in the editor but can be missing from the exported video.
- **Very long timelines are slower.** With about 1,000 clips, each AI change can freeze the window for 2 to 3 seconds. Redoing **Remove pauses** can take a minute.
- **AI-written code isn't sandboxed.** Code your AI writes for graphics, scenes and edits runs with your own permissions.
- **Some edits can read more of your files.** When New video or Studio runs without a window, the AI's own file tools can open only what that edit needs. New video runs in the chat instead with Codex or Antigravity, for Turbo, for a Short and a YouTube video together, for a kind of video you describe yourself, and when the run without a window can't start. Studio can fall back to a hidden letitedit window. There, the AI's own file tools aren't limited to the job's files.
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

This release's source is the "Source code" archives below (the same as this repository at `v1.0.0-beta-20261213.1`): the tool server, skills and installer scripts at the top, the editor in `src/`. Beside them: `mlt-63218a28-src.tar.gz`, the source of MLT (letitedit's patches to it are in `release/source/mlt-patches/`); `letitedit-1.0.0-beta-20261213.1-msys2-sources.tar`, the source of the MSYS2-built libraries the installer bundles (Qt, x264, x265, SoX, Rubber Band and the rest); and `shotcut-src-26.9.27.txz` (298 MB, SHA-256 `c20cef9e5e23acbbd2ba20a46e53919b923839a7f577584c0f9ec18aefa06576`), Shotcut 26.9.27's own source as Shotcut released it, the source of FFmpeg, frei0r, OpenCV and the other parts Shotcut's build compiled (two with the patches in `release/source/shotcut-patches/`). Where each program file's source is: `release/source/app-binaries-manifest.tsv`. How each part is built: `release/source/BUILD.txt`. The written offer: `release/source/WRITTEN-OFFER.txt`.

letitedit is Copyright (C) 2026 letitedit, free software under the GNU GPL version 3 or later. Every bundled part keeps its own copyright and licence (`THIRD-PARTY-NOTICES.md`, and `src/COPYING` for the editor). Website: https://letitedit.app
