# GPL / LGPL corresponding source for a letitedit release (prepared locally, NOT published)

Prepared 2026-10-20 (roadmap A6b). Nothing here has been uploaded or pushed. Publishing is the owner's decision.

## What a release of the editor must include (or offer)
letitedit's editor is GPL-3.0 (Shotcut) and bundles GPL FFmpeg/x264/x265 and LGPL Qt/MLT. Anyone who receives the
binaries must get the complete corresponding source, the licence texts and the notices:

1. **The fork's source**: `out\<stamp>\letitedit-fork-src.tar.gz` (full tree) and `letitedit-fork.patch`
   (the changes against upstream mltframework/shotcut 325c2cc6422d93567d4edb57f1fee401f73beea1). Regenerate with
   `bash make-fork-source.sh` after every editor rebuild; ship only the newest `letitedit-*.exe`
   (older builds' exact source was not kept). Use `out\20261020-065759` or newer
   (`out\20261020-065725` is a broken first run, see the note inside it).
2. **The patched MLT modules and framework** (`libmltqt6.dll`, `libmltplus.dll`, `libmlt-7.dll`):
   `out\<stamp>\mlt-63218a28-letitedit-src.tar.gz` + `mlt-patches\` (upstream MLT
   63218a28d21f1e64b5b9e6671b4ff9146023282c + 0001 fonts + 0002 bold/weights + 0003 captions to the end + 0004 a
   clip's links freed with it + 0005 a kept frame's decoder freed after a cache eviction + 0006 a closed resample filter freed + 0007 a frame's release no longer reads its freed cache item + 0008 one sound device at a time, Linux only), built with `C:\LetItEdit\engine-patches\build_modules.sh` (the modules) and
   `engine-patches\mlt-cache-held-item\build_libmlt.sh` (the framework, 0004, 0005 and 0007), `engine-patches\mlt-resample-close\build_resample.sh` (the resample module, 0006) (engine-patches\README.md).
3. **Upstream Shotcut 26.9.27's own dependency source** (FFmpeg n9.0.2, MLT 7.41.0, frei0r, movit, OpenCV,
   whisper.cpp ...): `upstream\shotcut-src-26.9.27.txz` (312 MB, SHA-256 matches the release's sha256sums.txt, kept in
   `upstream\`), with `shotcut-patches\` for the bigsh0t and LADSPA effects.
4. **MSYS2-packaged DLLs** (Qt 6.11.2, x264, x265, SoX, Rubber Band, libmad, HarfBuzz ...: 202 files, see
   `app-binaries-manifest.tsv`) and Eigen, compiled into two others: source archives listed in `msys2-sources.tsv`
   (86 packages from 82 archives, 780 MB incl. the full gcc source), downloaded with
   `python -I msys2_sources.py fetch <dir>` and all kept in `release\sources` since 3 Dec 2026 (MSYS2 removes old
   versions over time, so fetch a changed one at once).
5. **Licence texts and notices**: THIRD-PARTY-NOTICES.md, app\COPYING.txt (GPL-3), `licences\` (GPL-2, LGPL-2.1, LGPL-3 and
   the Windows libraries' notices), the Lottie Simple License (app\share\shotcut\elements).
6. **A different name** from "Shotcut" for the program (trademark/confusion; upstream asks forks to rebrand).

3 and 4 are attached to the same release as the installer. The written offer is a backup, installed with the program.

## Platform selection

`make_release_sources.py --platforms linux` prepares source for the Linux x86-64 .run. It checks the Linux engine
recipe and the eight MLT patch files at the supplied tools revision, including 0007 and 0008. Its SOURCES.txt identifies the
Linux engine. Use the populated build checkout for licence inputs and pin both source refs to the package build.
Windows is the default. `--platforms windows` and `--platforms both` both require a Windows DLL whose verified
manifest includes 0004, 0005 and 0007. The Linux-only release steps are in `release/public-repo/README.md`.

## Files here
| File | What |
|---|---|
| make-fork-source.sh | builds `out\<stamp>\` (fork tree + patch, patched MLT tree, BUILD.txt, SHA256SUMS) without touching src\ |
| mlt-patches\ | 0001 fonts-from-folders, 0002 Qt 6 font weights, 0003 captions to the end, 0004 a clip's normalizer links freed with it, 0005 a kept frame's decoder freed after a cache eviction, 0006 a closed resample filter freed, 0007 a frame's release no longer reads its freed cache item, 0008 one sound device at a time (Linux only) (the patches of engine-patches\modules) |
| BUILD.txt | how each binary was built |
| make_binary_manifest.py, app-binaries-manifest.tsv | every program file the installer ships (`motion\` and `setup\` too): SHA-256 and origin (fork, patched MLT, MSYS2 package+version, Shotcut 26.9.27 CI). Made with `--installer <checkout>\release\installer` after staging; `make_release_sources.py` refuses a list that is not exactly what the installer ships |
| shotcut-patches\ | bigsh0t-710e7345 and ladspa-swh-0bde1056: Shotcut's archive plus the patch is the exact source of those effects |
| known-binaries.tsv | the recorded origin, by SHA-256, of each program file that came with Shotcut's Windows build and is not byte-identical to an installed MSYS2 package, and of the three MLT modules patched here (a rebuilt one needs a new row); a file in neither is `unknown`. `make_release_sources.py` refuses a Windows bundle with a file whose source it does not carry, or whose origin in the list is not the one recorded or found here |
| msys2_sources.py, msys2-sources.tsv | MSYS2 source archive URLs, sizes and SHA-256s for the MSYS2 DLLs and compiled-in parts |
| upstream\ | shotcut-src-26.9.27.txz + the release's sha256sums |
| WRITTEN-OFFER.txt, WRITTEN-OFFER-linux.txt | the written offers the installers ship; `make_public_repo.py` puts the release's own page in the public copy |

## Other GPL programs letitedit uses (separate programs, not linked)
- FFmpeg 8.1 GPL with vid.stab, libass and drawtext (models\ffmpeg-vidstab), n8.1.3-27-g8dca1586f4: not shipped; downloaded
  from FFmpeg-Builds on GitHub on first use, one exact file (`release/installer/records/ffmpeg-vidstab-SOURCE.md`). Source:
  FFmpeg commit 8dca1586f4, the FFmpeg-Builds scripts at 5031c6f1082414e53688d39e521849905071070d, and the libraries those
  scripts pin. Handing the program out ourselves would need all of that beside it; LICENSE.txt and an offer are not enough.
- Blender 4.5.14 / 5.2 (vfx\blender): GPL-3.0-or-later; source at https://download.blender.org/source/ ; best
  downloaded by the installer, not shipped.
- espeak-ng (inside the espeakng-loader wheel) and phonemizer-fork: GPL-3.0; sources on PyPI (sdists) and
  https://github.com/espeak-ng/espeak-ng .
- PyAV wheel's bundled FFmpeg with x264/x265 (GPL): source per the PyAV wheel build (https://github.com/PyAV-Org/pyav-ffmpeg).
