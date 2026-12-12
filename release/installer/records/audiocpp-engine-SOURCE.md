# audio.cpp v0.9.7: the native sound engine, a first-use download

Used by `bridge/letitedit/sound/audiocpp.py` (made music: `music_native.py`, `letitedit_music_make`) as a separate
program run by command line (`audiocpp_cli`), never linked. Downloaded once, the first time made music needs it; not in
the installer. The same engine is meant to run YuE 2 and HTDemucs stems later (#68).

- Source: https://github.com/0xShug0/audio.cpp/releases/tag/v0.9.7 (tag v0.9.7, commit fec88ae2319534ccb5c2e42e6f7ef35ca9d3ff9c)
- File: https://github.com/0xShug0/audio.cpp/releases/download/v0.9.7/audio-v0.9.7-bin-windows-x64-cpu-portable.zip
  - size 38,205,663 bytes; sha256 d6eb194ad9e009d962ac0274825bb042e12d9db82976ca992d6c27cbc6bd078f
  - unpacks to audiocpp_cli.exe with ggml.dll, ggml-base.dll and one ggml CPU library per processor generation
    (ggml-cpu-x64, -sse42, -sandybridge, -haswell, -skylakex, -icelake, -cascadelake, -cannonlake, -alderlake), the
    Microsoft C++ runtime DLLs, LICENSE, model_specs
- Licence: Apache-2.0 (https://github.com/0xShug0/audio.cpp/blob/v0.9.7/LICENSE; LICENSE is in the archive). ggml inside: MIT.

Off Windows (the manifest's 'linux' and 'macos' blocks, read by host.for_system, written in make_manifest.py):
- Linux x86-64: https://github.com/0xShug0/audio.cpp/releases/download/v0.9.7/audio-v0.9.7-bin-ubuntu-x64-cpu-portable.tar.gz,
  73,750,946 bytes, sha256 32b0e038296de3ebc4aff83d8b24d8cea4f620c9a7420cfacf1914895d7027f5 (unpacks to `audiocpp_cli`
  with `libggml*.so` beside it, one `libggml-cpu-*.so` per processor generation; plain files, no links).
- macOS Apple silicon: https://github.com/0xShug0/audio.cpp/releases/download/v0.9.7/audio-v0.9.7-bin-macos-arm64-metal.tar.gz,
  42,090,031 bytes, sha256 10a56675e169c68a3c61fbf87d9243e3cb549352e74babc919cdf93ab86f215f (not run yet: the Mac's own task, T488).

**Why the portable builds (#179, 10 Dec 2026):** v0.9.7's plain `-cpu` builds (Windows
`audio-v0.9.7-bin-windows-x64-cpu.zip`, sha256 840b9e30...7e9b; Linux `audio-v0.9.7-bin-ubuntu-x64-cpu.tar.gz`,
sha256 6d6069c2...bb57, pinned until then) were compiled for AVX-512: on a processor without it (the Dell's i7-6820HQ;
most home PCs) the engine stopped about 2 s in with an illegal instruction (exit -4) in `ggml_cpu_init`. The earlier CPU
times were measured on an Azure Xeon that has AVX-512, so nothing caught it. The `-cpu-portable` builds load, at
start-up, the ggml CPU library this processor runs (plain x86-64 up to AVX-512; AVX2 here). The release's CUDA build and
`-vulkan-portable` builds carry the same per-processor libraries; its plain `-vulkan` build is one program and ran on
this desktop's Ryzen 7 3700X (no AVX-512) on 5 Dec, but neither is pinned. letitedit's hardware reading also reads the
processor (`host.cpu_features`, `audiocpp.cpu_unfit`): a processor without AVX2, or not x86-64, gets no made music
and a plain reason, and the library song or written score is used instead.

The SHA-256 of each file is GitHub's own digest for the release asset, checked again on the downloaded Windows and Linux
files (T67, 5 Dec 2026). The engine is CI-built by the project on GitHub's runners. The command-line program has no
network code (read in T467); the archive also holds `audiocpp_server` and a model manager, which letitedit never runs.
To move to a newer release: new digests here and in make_manifest.py, `audiocpp.VERSION`, and the music check again.
