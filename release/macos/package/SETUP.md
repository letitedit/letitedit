# letitedit for Mac: the setup step and the tools folder

`setup.sh` is what `letitedit.app` runs each time it opens. The design is `tests/t486/PLAN.md` (2.1, 2.2, 2.4, 2.5);
this is what the payload staging and the editor rely on.

## What the payload must hold (`Contents/Resources/payload/`)

The Linux package's layout (`release/linux/package/stage_payload.py`: `release/installer/letitedit.iss` read as it is),
with these differences:

| In the payload | From | Note |
|---|---|---|
| `setup/setup.sh`, `setup/install_env.sh` | `release/macos/package/` | the Mac's own |
| `uninstall.sh`, `Uninstall letitedit.command` (top level) | `release/macos/package/` | both executable |
| `setup/activate_version.py` | `release/linux/package/` | shared with Linux |
| `setup/relocate.py`, `setup/letitedit_setup.py` | `release/installer/files/setup/` | as `letitedit.iss` ships them |
| `setup/uv/uv` | uv for Apple chips, pinned | executable |
| `setup/env/requirements-bridge.txt`, `requirements-bridge-nodeps.txt`, `licence_scan.py` | `release/env/` | `onnxruntime` for `onnxruntime-directml` |
| `setup/letitedit-install.json` | written at staging | `{"product": "letitedit", "version": "1.0.0-beta-<build>", "build": "YYYYMMDD.N", "editor": "letitedit-<build>.sh", "system": "macos-arm64", "built": "...", "python": "3.14.7"}`; `"version"` and `"build"` are required, each as `"key": "value"` on a line |
| `motion/node/bin/node` and its licence | Node 22.15.1 darwin-arm64 | |

**Not in the payload** (setup makes them, and refuses a payload that has them): `app/`, `env`, `python`, `.prefix`,
`.package-files`; nothing in `activate_version.py`'s `DATA_ROOTS` or `DATA_FILES` (`package_path`). No `install.sh`,
no desktop entry, no `README-LINUX.txt`. Leave out `__pycache__` and `.DS_Store`.

## The tools folder after setup

    <root>/                                   default ~/Library/Application Support/letitedit
      .letitedit-versions/release.<id>/       the payload fitted to <root>; current -> the active one
      .letitedit-versions/runtime.<id>/       python/ and env/, reused while the package lists stay the same
      .letitedit-versions/install.log, setup-status
      env, python, bridge, skills, ...        links into the current release
      app/letitedit.app -> the app            relinked each time the app opens from somewhere else
      app/letitedit-<build>.sh                starts that app's editor with LETITEDIT_ROOT=<root>
      app/ai-assist-executable.txt            names it (the tools read the build number from the name)
      appdata/, instances/, cache/, models/, envs/, settings.json, chat/panel.json   never touched by an update

Outside it: `~/Library/Caches/letitedit/fonts.d/50-letitedit.conf` (the font library for the app's FFmpeg).

## Running it

    sh <app>/Contents/Resources/payload/setup/setup.sh [--root <folder>] [--app <bundle>] [--repair]
    sh "<root>/setup/setup.sh" --repair                     the installed app's copy, again
    sh "<root>/uninstall.sh" [--all] [--yes] [--keep-app] [--wait-pid <n>]

Protocol lines start `letitedit-setup: ` (standard output, and `<root>/.letitedit-versions/setup-status` while a run
holds the lock): `ready`, `working`, `pid <n>`, `step <n>/4 <text>`, `note <text>`, `done`, `failed <text>`, `busy`,
`move <text>`. Exit codes: 0, 1 failed, 64 bad options, 75 busy, 77 move the app to Applications first.

Tests: `bridge/tests/repo/test_mac_package.py` (a Mac only; throwaway folders and a stand-in uv).
