# mlt-sdl2-audio-reopen: one sound device at a time

**Where:** MLT's SDL2 module, `src/modules/sdl2/consumer_sdl2_audio.c` (`lib/mlt-7/libmltsdl2.so` on Linux), the consumer
the editor's player uses, MLT 7.41.0 at commit `63218a28`. The code is not compiled on Windows (`#ifndef _WIN32`): the
Windows `libmltsdl2.dll` is stock.

## The problem

The consumer fills a small buffer that the sound device's callback empties. When the device takes nothing for a second
the consumer logs "audio timed out" and, at the next frame, opens the device again. Nothing closes the first one. When
it wakes, two devices call the same callback and drain the same buffer: sound goes out at twice the speed until the
queue of pictures waiting to be shown is full (16 frames), and from then on plays about 0.7 s ahead of the picture with
parts of it in each device's stream. It stays so until the app is closed.

## When it happens

On Linux with PulseAudio, at the first sound after the sound server starts: the device opened by the player takes its
first samples more than a second after it was opened.

## The fix

The consumer remembers its device and closes it before it opens another, and when it stops.

## Proof (Ubuntu 26.04 browser desktop, PulseAudio 17, a null output)

Sound recorded from the output's monitor and picture from the screen, both against a common mark; the clip's own sound and
pictures matched to them.

| | Stock module | With this patch |
|---|---|---|
| Cold start (container restarted, first launch, a video opened) | timed out 2 of 2 | timed out 2 of 2 |
| Streams the sound server then shows | 2 | 1 |
| First sound heard is the clip's | 0.77 s in | 0.00 s in |
| Sound against picture | 0.70 s ahead, constant | within 0.04 s |
| Later launches (no time-out): streams, sync | 1, within 0.04 s | 1, within 0.04 s |
