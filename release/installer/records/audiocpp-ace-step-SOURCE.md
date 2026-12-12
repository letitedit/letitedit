# ACE-Step 1.5 turbo with its planner, one GGUF for audio.cpp: a first-use download

Used by `bridge/letitedit/sound/music_native.py` (`letitedit_music_make` on the native engine). Downloaded once, the
first time made music runs natively; not in the installer.

- Source: https://huggingface.co/audio-cpp/audio.cpp-gguf
- Revision: 680397a54fcb7164b8bbcbb6c124b15f225f0806
- File: https://huggingface.co/audio-cpp/audio.cpp-gguf/resolve/680397a54fcb7164b8bbcbb6c124b15f225f0806/ACE-Step1.5-GGUF/turbo/ace-step-1.5-turbo-q8_0.gguf
  - size 6,185,468,096 bytes; sha256 1f0015f81c10a1182531e6207c7aeaa060b8cad3470a2f88daa3cb74ed636e63
- Licence: MIT (ACE-Step 1.5 code and weights: https://huggingface.co/ACE-Music/Ace-Step1.5, https://github.com/ACE-Music/ACE-Step-1.5/blob/main/LICENSE); the Qwen3-Embedding-0.6B text encoder inside is Apache-2.0 (https://huggingface.co/Qwen/Qwen3-Embedding-0.6B). audio.cpp's own list: docs/model_licenses.md, `ace_step`, MIT, commercial use yes.

What is in the one file: the turbo music model (DiT, 2B) at Q8_0, the 5 Hz planner language model 1.7B, the text
encoder, the sound decoder (VAE) and the configuration and tokenizer files the package spec names: audio.cpp's package
`ace_step_turbo_q8_0` (`model_specs/ace_step.json` at v0.9.7). It is the audio.cpp project's conversion of the
`ACE-Music/Ace-Step1.5` weights (the repository's card names the original). The SHA-256 is the Hub's own LFS digest,
checked again on the downloaded file (T67, 5 Dec 2026). The Hub's old `ACE-Step/` names answer with `ACE-Music/`
(the organisation's rename, T466 step 0). Ungated: no account or key.
