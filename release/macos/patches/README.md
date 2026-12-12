# Patches to the Mac build's libraries

`build-deps.sh` applies these to the unpacked sources before it builds them (Mac only; Windows and Linux take their
libraries elsewhere).

- `sdl2-output-without-microphone.patch` (SDL 2.32.10, `src/audio/coreaudio`). Playing sound to a device that also has
  inputs (a USB headset, many audio interfaces, a virtual Mac's sound card) makes macOS ask "letitedit would like to
  access the microphone" though nothing records: Core Audio counts every stream of the device the sound goes to, inputs
  included, whichever API plays (AudioQueue, AUHAL with input off, an IOProc, AVPlayer; macOS 14 and 26). With the
  patch, SDL's playback to such a device goes through a private multi-output ("stacked") aggregate device that wraps
  it and has output streams only; the device's own sound still plays, and nothing asks. A device without inputs (a
  Mac's built-in speakers, HDMI) is used directly, as before. Recording (the voiceover) still asks, when it
  starts. Proof: `tests/t486/REPORT-mic.md`.
