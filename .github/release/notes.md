letitedit 1.0.0-beta-20261212.1 for **Mac with Apple chips** (M1 or newer) is a free video editor you can use with your own AI.
It needs macOS 14 Sonoma or newer. This first Mac beta is not signed by Apple yet, so macOS asks you to confirm it once.

### Install

1. Download **[letitedit-1.0.0-beta-20261212.1-macos-arm64.dmg](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261212.1/letitedit-1.0.0-beta-20261212.1-macos-arm64.dmg)** (535 MB).
   To verify it, download the matching `.sha256` file and run `shasum -a 256 -c letitedit-1.0.0-beta-20261212.1-macos-arm64.dmg.sha256` in Terminal, in the
   same folder. SHA-256: `f82b4d889e8800d6c3afcc15b904cead960e45abe551fbf0d883beeeddcb7228`. All release files are also listed in `SHA256SUMS.txt`.
2. Open the downloaded file and drag **letitedit** onto **Applications**. (If Safari asks whether to allow downloads
   from the site, click **Allow** first.) Then eject the letitedit disk (the eject button beside it in Finder's
   sidebar): while it is still open, **Open Anyway** in step 3 can keep failing.
3. Open **letitedit** from Applications. macOS stops it the first time, because this beta isn't signed by Apple yet:
   - **macOS 15 Sequoia and newer:** a message says "letitedit" Not Opened: Apple could not verify "letitedit" is
     free of malware. Click **Done** (not Move to Trash). Open **System Settings > Privacy & Security** and scroll
     down to **Security**, where it says "letitedit" was blocked to protect your Mac. Click **Open Anyway**. In
     Open "letitedit"?, click **Open Anyway** again, then enter your Mac's password and click **OK**.
   - **macOS 14 Sonoma:** Control-click (or right-click) **letitedit** in Applications and choose **Open**. macOS
     may first check it for up to a minute. If the message ("letitedit" can't be opened because Apple cannot check
     it for malicious software) has only **OK**, click **OK** and Control-click **Open** once more. When the message
     has an **Open** button, click **Open**.

   You do this once for each version you download. After that letitedit opens like any other app.
4. The first time it opens, letitedit sets up its AI tools in the background (one to two minutes on a fast
   connection; it needs the internet and about 3 GB of free space). You can edit by hand while it does.
5. macOS should ask whether letitedit may use the microphone only when you press Record for a voiceover. If it asks
   at another time, you can click **Don't Allow**: letitedit records only when you press Record. To record a
   voiceover later, allow it in **System Settings > Privacy & Security > Microphone**.

letitedit keeps its tools in `~/Library/Application Support/letitedit` and your videos in `~/Movies/letitedit`.
To update, download the new version and drag it onto Applications, choosing **Replace**; macOS asks for step 3 once
more. Your settings, videos and downloaded models stay.

### What's in the Mac beta

The same editor, tools and Looks as the Windows and Linux betas, with your own Claude Code or Codex.

### First-use downloads

letitedit downloads models from their makers when you first use a feature, and says how big each download is.
On a Mac the models run on the processor. Speech to text, search, speakers, sound labels, voice separation and voices
are offered; the local picture model, a voice copied from a sample and AI-made music don't run on a Mac yet
(your AI looks at the frames, uses Chatterbox voices, or writes a score or uses a song instead).

### Known limits in this beta

- **Not signed by Apple yet.** You confirm it once (step 3). A signed version will follow.
- **New video runs in the chat for now.** letitedit tells you it is making the video in this window instead, and
  carries on. That way skips the separate web research step, some of the checks between stages, and carrying on by
  itself after a stop. A fix is planned.
- **A finished Short can take an hour or more.** Turbo is much quicker, but it skips the full review. Keep the Mac
  awake and letitedit open until it finishes.
- **Check that you got the finished video.** If your AI reaches its limit or stops early near the end, letitedit can
  say it is done without a final video, or hand over the rough cut. Watch it before you post it, and use **Continue
  the edit** if it isn't finished.
- **After you change the volume or an effect on a whole track, check the next export.** It can keep the old sound or
  picture.
- **Caption checks are not complete.** Watch the video before you post it.
- **Apple chips only, macOS 14 or newer.** Intel Macs aren't supported.
- **Motion graphics** use Google Chrome or Microsoft Edge when the Mac has one; otherwise the first motion clip
  downloads a headless Chrome from Google (97.5 MB).
- **Antigravity isn't available on Mac yet.** Use Claude Code or Codex.
- **Speed ramps with sound and the shake fix use simpler methods** than on Windows.

### Uninstall keeps your finished work

In letitedit, choose **letitedit > Uninstall letitedit...**. If you already moved the app to the Trash, double-click
**Uninstall letitedit.command** in `~/Library/Application Support/letitedit`. Either way it takes letitedit out of
Claude Code's and Codex's settings, removes the program and its downloaded models, and keeps your settings, videos and
My Looks unless you tick the box to remove them too.

### Source

The tag's Source code archives include the editor, tools, Mac build scripts and MLT patches. The attached
`mlt-63218a28-src.tar.gz` contains the MLT source. `shotcut-src-26.9.27.txz` is Shotcut's upstream source distribution.
See `release/source/BUILD.txt` and `release/source/WRITTEN-OFFER.txt` for build and source details.
The sources of the engine and libraries built for this package (FFmpeg, OpenCV, x264, x265, MLT with Glaxnimate, GLib,
Cairo, SoX and the other parts and libraries), with the MLT patches and build scripts, are attached in one file:
[letitedit-1.0.0-beta-20261212.1-macos-engine-sources.tar](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261212.1/letitedit-1.0.0-beta-20261212.1-macos-engine-sources.tar).
Its `mac-sources.tsv` lists each part with its address and commit or SHA-256, and the address of Qt's source.

Copyright (C) 2026 letitedit. letitedit is GPL version 3 or later. Bundled components retain their licences.
