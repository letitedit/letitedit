letitedit {version} for **Linux x86-64** is a free video editor you can use with your own AI.
The Linux package has been tested on Ubuntu 22.04, 24.04 and 26.04, and on Fedora 41.

### Install

1. Download **[{installer}](https://github.com/{repo}/releases/download/{tag}/{installer})** ({installer_size}).
   To verify it, download the matching `.sha256` file and run `sha256sum -c {installer}.sha256` in the same folder.
   SHA-256: `{installer_sha256}`. All release files are also listed in `SHA256SUMS.txt`.
2. Run `sh {installer}` as your normal user. Allow 4 GB of free space and an internet connection while the installer sets up Python.
3. Open **letitedit** from your app menu or run `letitedit`. The default installation folder is `~/.local/share/letitedit`.

To use another folder, add `--dir <folder>` when installing. To update, run the new package with the same folder.
The installer checks the replacement and keeps your previous version.

### Known limits in this beta

- Code an AI writes for graphics, code scenes and edits runs with your own permissions. A system sandbox for it is planned.
- Antigravity isn't available in the Linux build yet. Use Claude Code or Codex for the chat and New video.
- When New video falls back to running in a hidden letitedit window, the AI's own file tools there aren't limited to the job's files.

### Source

The tag's Source code archives include the editor, tools, Linux build scripts and MLT patches. The attached
`{mlt}` contains the MLT source. `{shotcut_src}` is Shotcut's upstream source distribution.
See `release/source/BUILD.txt` and `release/source/WRITTEN-OFFER.txt` for build and source details.
The release's shared libraries and Qt plugins each have a version, licence and source link in the inventory.
[LINUX-SOURCES.txt](https://github.com/{repo}/releases/download/{tag}/LINUX-SOURCES.txt)

Copyright (C) 2026 {holder}. letitedit is GPL version 3 or later. Bundled components retain their licences.
