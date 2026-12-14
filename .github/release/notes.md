letitedit 1.0.0-beta-20261213.3 for **Mac with Apple chips** (M1 or newer) is a free video editor you can use with your own AI.
It needs macOS 14 Sonoma or newer. This beta is not signed by Apple yet, so macOS asks you to confirm it once.

### Install

1. Download **[letitedit-1.0.0-beta-20261213.3-macos-arm64.dmg](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261213.3/letitedit-1.0.0-beta-20261213.3-macos-arm64.dmg)** (535 MB).
   To verify it, download the matching `.sha256` file and run `shasum -a 256 -c letitedit-1.0.0-beta-20261213.3-macos-arm64.dmg.sha256` in Terminal, in the
   same folder. SHA-256: `2c2184d037bbd1c6e2e1c2cfc0f57fff196694ad0f2bd2c8580a9710563e2fae`. All release files are also listed in `SHA256SUMS.txt`.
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
more. Your settings, videos and downloaded models stay. **After updating, open Connect Your AI and press Reconnect
tools once for each AI you use.** Until you do, your AI keeps the last version's editing instructions.

### New since the last Mac beta

- **New video no longer falls back to the chat on a default install.** With Claude Code it now starts its own way, without a window. We have tested its first steps on a Mac, not yet a whole video made this way.
- **New video finishes the job.** It counts as done only when the full-size video is exported and that same file has been reviewed, never on a rough cut. letitedit no longer refuses its own save partway through, which could end a video before its export. **Continue the edit** now also works after an interrupted review or a failed export. (Turbo still skips the full review.)
- **Exports match your last change.** After you changed the volume or an effect on a whole track, the next export could keep the old sound or picture. Fixed. Exporting an unchanged video again is now a quick copy.
- **Two crashes fixed:** **Remove pauses** on a long recording, and pressing Cmd+Z again during a slow Undo.
- **Your own edits are safer beside the AI's.** The AI waits while an Undo or another long task runs. Before it changes or undoes something in the open window, letitedit checks whether you changed the timeline in the meantime.
- **Put a post on screen.** Give the chat a link to a public X post, a Reddit post or a news article. letitedit makes a picture of the real one, and your AI places it, highlights lines and moves it in time with what you say.
- **Fewer surprises at the start.** The clips you ticked stay ticked when you cancel New video and come back, and a folder with nothing to edit says so.

### First-use downloads

letitedit downloads models from their makers when you first use a feature, and says how big each download is.
On a Mac the models run on the processor. Speech to text, search, speakers, sound labels, voice separation and voices
are offered; the local picture model, a voice copied from a sample and AI-made music don't run on a Mac yet
(your AI looks at the frames, uses Chatterbox voices, or writes a score or uses a song instead).

### Known limits in this beta

- **Not signed by Apple yet.** You confirm it once (step 3). A signed version will follow.
- **A finished Short can take an hour or more.** Turbo is much quicker, but it skips the full review. Keep the Mac
  awake and letitedit open until it finishes.
- **An edit can still stop early,** for example when your AI plan reaches its limit. letitedit then says your video stopped before it was finished. Press **Continue the edit**.
- **Finished doesn't always mean ready to post.** The review can end with things it would still change, and it lists them. Watch the video before you post it.
- **Save your project when a video is ready.** When New video runs in the chat, the finished edit is open in letitedit but not saved yet. Press **Cmd+S**, or choose **Yes** when letitedit asks as you close it. With **No** the project goes back to an earlier cut; the exported video stays.
- **Don't open and save a project while your AI is working on it without a window.** If you save just as the AI writes the same file, your save can be lost. Wait until it finishes, or have the project open in letitedit before you ask.
- **Effects drawn from the sound** (a waveform or a spectrum) show in the editor but can be missing from the exported video.
- **Very long timelines are slower.** With about 1,000 clips, each AI change can freeze the window for 2 to 3 seconds. Redoing **Remove pauses** can take a minute.
- **AI-written code isn't sandboxed.** Code your AI writes for graphics, scenes and edits runs with your own permissions.
- **Some edits can read more of your files.** When New video runs without a window, the AI's own file tools can open only what that edit needs. New video runs in the chat instead with Codex, for Turbo, for a Short and a YouTube video together, for a kind of video you describe yourself, and when the run without a window can't start. There, the AI's own file tools aren't limited to the video's files.
- **Caption checks are not complete.** Watch the video before you post it.
- **Apple chips only, macOS 14 or newer.** Intel Macs aren't supported.
- **Motion graphics** use Google Chrome or Microsoft Edge when the Mac has one; otherwise the first motion clip
  downloads a headless Chrome from Google (97.5 MB).
- **Antigravity isn't available on Mac yet.** Use Claude Code or Codex.
- **Speed ramps with sound and the shake fix use simpler methods** than on Windows.

### Uninstall keeps your finished work

In letitedit, choose **letitedit > Uninstall letitedit...**. If you already moved the app to the Trash, double-click
**Uninstall letitedit.command** in `~/Library/Application Support/letitedit`. Either way it removes
the program and its downloaded models. It keeps your settings and saved Studio jobs unless you tick the box to remove
them too. Your videos and My Looks always stay. In this beta, letitedit's entry and its editing skills can stay behind in
Claude Code and Codex, although the window says they are gone. To take them out, run `claude mcp remove --scope user letitedit`
in Terminal, remove the `[mcp_servers.letitedit]` block from `~/.codex/config.toml`, and delete the folders whose names
start with `letitedit` in `~/.claude/skills` and `~/.codex/skills`.

### Source

The tag's Source code archives include the editor, tools, Mac build scripts and MLT patches. The attached
`mlt-63218a28-src.tar.gz` contains the MLT source. `shotcut-src-26.9.27.txz` is Shotcut's upstream source distribution.
See `release/source/BUILD.txt` and `release/source/WRITTEN-OFFER.txt` for build and source details.
The sources of the engine and libraries built for this package (FFmpeg, OpenCV, x264, x265, MLT with Glaxnimate, GLib,
Cairo, SoX and the other parts and libraries), with the MLT patches and build scripts, are attached in one file:
[letitedit-1.0.0-beta-20261213.3-macos-engine-sources.tar](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261213.3/letitedit-1.0.0-beta-20261213.3-macos-engine-sources.tar).
Its `mac-sources.tsv` lists each part with its address and commit or SHA-256, and the address of Qt's source.

Copyright (C) 2026 letitedit. letitedit is GPL version 3 or later. Bundled components retain their licences.
