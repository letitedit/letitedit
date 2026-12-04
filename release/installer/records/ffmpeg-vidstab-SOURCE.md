# FFmpeg 8.1 (GPL) with vid.stab, libass and drawtext: the first-use download (Windows)

Used by `bridge/letitedit/core/media.py` for text layers (`{ass}` items; the ass, subtitles and drawtext filters) and by
`bridge/letitedit/review/fix_post.py` for shake fix (vidstabdetect, vidstabtransform), as a separate program run by
command line, never linked. Downloaded once, the first time one of them needs it; not in the installer.

- File: https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/autobuild-2026-10-31-12-59/ffmpeg-n8.1.3-27-g8dca1586f4-win64-gpl-8.1.zip
  - size 194,182,300 bytes; sha256 401dffcf14c301082e1fc03b0bc876b92ea676bfc521fc56e80a1537d137034f
  - unpacks to extracted\ffmpeg-n8.1.3-27-g8dca1586f4-win64-gpl-8.1\bin\ffmpeg.exe
- Licence: GPL-3.0-or-later as built (FFmpeg with --enable-gpl --enable-version3, no --enable-nonfree; LICENSE.txt is in the zip); build scripts MIT (https://github.com/FFmpeg-Builds/FFmpeg-Builds). Used as a separate program (run, not linked).

FFmpeg: commit 8dca1586f4 (n8.1.3-27), https://github.com/FFmpeg/FFmpeg/tree/8dca1586f4 . Build scripts: commit
5031c6f1082414e53688d39e521849905071070d, https://github.com/FFmpeg-Builds/FFmpeg-Builds/tree/5031c6f1082414e53688d39e521849905071070d ;
`scripts.d` there names each library compiled in, with its repository and commit. They include x264, x265, vid.stab,
Xvid, xavs2, davs2, Rubber Band, libass, FreeType, Fontconfig, FriBidi, HarfBuzz, and libdvdread/libdvdnav built with
libdvdcss. The zip holds `bin`, `doc`, `presets` and one LICENSE.txt (GPL-3); it has no separate notices for the libraries.

The project keeps the last build of each month for two years and the last 14 daily builds (its README, "Release
Retention Policy"); this is October 2026's last build. Its SHA-256 is GitHub's own digest for the release file, checked
again on the downloaded file. A file that differs in size or SHA-256 is refused and deleted, and there is no other
address: `latest` is rebuilt every day and is never used. At each release: check that the address answers and the digest
is the same; choose a newer month-end build well before October 2028.

Earlier downloads keep working and are not replaced: `ffmpeg-n8.1-latest-win64-gpl-8.1.zip` and
`ffmpeg-n8.1.3-18-g46d899d7a0-win64-gpl-8.1.zip` in models\ffmpeg-vidstab (the second name may hold the 19 October build
or a later daily one; models\downloaded.json has its SHA-256). Deleting models\ffmpeg-vidstab makes the next use fetch
the exact build above.
