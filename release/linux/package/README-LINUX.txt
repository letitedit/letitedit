letitedit for Linux
===================

letitedit is a video editor you edit with your own AI (Claude Code or Codex). Every AI edit lands on a real timeline
you can change by hand.

Installing
  sh letitedit-<version>-linux-x86_64.run
It installs for you alone, into ~/.local/share/letitedit (another folder: add --dir <folder>), with no administrator
rights. It needs a 64-bit Intel or AMD computer with Ubuntu 22.04, Debian 12, Fedora 36 or a newer system like them,
4 GB free, and the internet for a few minutes while it sets up its Python tools. If the system lacks a library the
editor needs, the installer says which and gives the command that adds it.

Updating
  Run the new .run file with the same --dir, if you chose one. It checks the replacement before
  switching, keeps the previous version, and reuses working Python packages when the lists match.
  For a fresh copy of the Python tools, add --repair. Install logs are in .letitedit-versions/.

Starting
  From your app menu (letitedit), or run: letitedit
Connect it to Claude Code or Codex (the installer offers to): <install folder>/letitedit-setup

The first time a feature needs an AI model (speech to text, for instance), letitedit downloads it and says how big it
is. Without an NVIDIA graphics card of at least 6 GB, speech to text is English only and slower, and AI-made music
isn't available; below 8 GB your AI looks at frames itself. NVIDIA cards are untested on Linux.

Removing
  <install folder>/uninstall.sh
Your settings, Studio jobs (including videos, subtitles and projects), New video runs and files you added to the
installation stay in place. The program and its downloaded models are removed.
Add --all to remove those working folders and settings too.

letitedit is free software under the GNU General Public License, version 3 (LICENSE.txt); the parts it ships and their
licences: THIRD-PARTY-NOTICES.md and the licences folder.
