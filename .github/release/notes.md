letitedit 1.0.0-beta-20261202.3 for **Linux x86-64** is a free video editor you can use with your own AI.
The Linux package has been tested on Ubuntu 22.04, 24.04 and 26.04, and on Fedora 41.

### Install

1. Download **[letitedit-1.0.0-beta-20261202.3-linux-x86_64.run](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261202.3/letitedit-1.0.0-beta-20261202.3-linux-x86_64.run)** (580 MB).
   To verify it, download the matching `.sha256` file and run `sha256sum -c letitedit-1.0.0-beta-20261202.3-linux-x86_64.run.sha256` in the same folder.
   SHA-256: `b7b99ed6fc5b1db355ec9d4c63ded529d1190bf45dbbda1189268561506f56f5`. All release files are also listed in `SHA256SUMS.txt`.
2. Run `sh letitedit-1.0.0-beta-20261202.3-linux-x86_64.run` as your normal user. Allow 4 GB of free space and an internet connection while the installer sets up Python.
3. Open **letitedit** from your app menu or run `letitedit`. The default installation folder is `~/.local/share/letitedit`.

To use another folder, add `--dir <folder>` when installing. To update, run the new package with the same folder.
The installer checks the replacement and keeps your previous version.

### Known limits in this beta

- Code an AI writes for graphics, code scenes and edits runs with your own permissions. A system sandbox for it is planned.
- Antigravity isn't available in the Linux build yet. Use Claude Code or Codex for the chat and New video.
- When New video falls back to running in a hidden letitedit window, the AI's own file tools there aren't limited to the job's files.

### Source

The tag's Source code archives include the editor, tools, Linux build scripts and MLT patches. The attached
`mlt-63218a28-src.tar.gz` contains the MLT source. `shotcut-src-26.9.27.txz` is Shotcut's upstream source distribution.
See `release/source/BUILD.txt` and `release/source/WRITTEN-OFFER.txt` for build and source details.
The release's shared libraries and Qt plugins each have a version, licence and source link in the inventory.
[LINUX-SOURCES.txt](https://github.com/letitedit/letitedit/releases/download/v1.0.0-beta-20261202.3/LINUX-SOURCES.txt)

Copyright (C) 2026 letitedit. letitedit is GPL version 3 or later. Bundled components retain their licences.
