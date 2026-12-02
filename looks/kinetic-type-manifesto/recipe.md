# Kinetic Typography Manifesto: the recipe (made with code, no footage)

A 15-30 s vertical clip (16:9 when asked) made only of words: a short manifesto in giant type that snaps, scales,
flips colour and wipes on the beat, with an impact hit under every slam word. The person gives the message (a few lines
or a topic and the facts); nobody is asked anything. No footage, no pictures.

Tools: `letitedit_project_new` (no footage: the project goes in the person's Videos folder); `letitedit_music_write`
for the track first (its beat grid times every word), or a CC0 library song with its beats read; one
`letitedit_code_scene` for the whole clip, built with `M.craft` (below; every word on the beat grid); `letitedit_assets` for
the impact hits and the riser; `letitedit_voice` only if a voice reads it; `{op: look, id: kinetic-type-manifesto}`.

## How it's built
One `letitedit_code_scene` for the whole clip, its script written with the motion-craft kit (`C = M.craft`;
letitedit-motion section 10), never a flat 2D canvas: `C.scene` for every scene's live atmosphere; `C.rig` for real 3D
depth and a fixed camera pose for each composition (`C.rig`, `C.dof`); `C.card` for every panel, pane or bubble; `C.text` and
`C.play` for type (masked reveals, springs, stagger); `C.scenes` for the transitions between scenes, the meta ones
included (`dive`, `pullout`, `playhead`, `letter`, `portal`); `C.impact` and `C.flashLayer` for hits; `C.safe()` for
where readable text may go. Raw canvas drawing only inside a card (a waveform, a chart, a code line's caret), never
for the whole frame, and never a perspective projection of your own: the depth is `C.rig`'s.
- Words that are only on screen (the name card, a closing line) are not spoken: they stay out of the brief's
  `must_keep` and `claims`, which are checked by ear; check them on the frames instead.

## Nothing false
- Every claim comes from the person's words or the facts they give. No invented numbers, users, quotes or reviews.
- A product or brand is named as plain text only; its logo only as a file the person supplies, never redrawn.

## The words (write them first)
- 25-60 words for 20-30 s: short lines of 1-4 words, each line one idea, a rhythm of three ("Your footage. Your AI.
  Your timeline."), one turn ("No credits." / "Just edits.") and a closing line that names the thing.
- Mark each line's stressed word: it gets the size, the colour or the hit.

## Timing
- Write or pick the track first (120-130 BPM, a clear kick). Lay the words on its beat grid: a new word or line on
  every beat or every other beat, a hold of 2-4 beats after each idea, the last line held 1.5-2.5 s.
- With a voice: generate it first and place each word on its spoken start (`letitedit_words` on the voice file); the
  music follows the voice, not the other way round.
- Moves are fast: a slam is 3-5 frames, a wipe 4-8 frames, a colour flip on a single frame. Nothing eases in slowly.

## Type and layout
- One heavy face (Anton, Archivo Black or Inter 900), capitals, tracking -2% to -5%, line height 0.85-0.95.
- The stressed word fills 60-90% of the frame width; other words 30-60%; never more than 6 words on screen.
- Layouts change every few lines: centred stack, left-aligned stack, one word rotated 90 degrees, a word split over two
  lines, a word inside a block. Keep everything inside the apps' uncovered area (the top 12%, the right-hand 14% from
  40-85% down and the bottom 20% stay clear).

## Moves (`C.play` and `C.scenes`, springs with high stiffness)
- Scale snap: in at 115-130% (or from 0), settle to 100% in 3-5 frames with a 5-10% overshoot.
- Mask wipe: a bar of the next colour crosses the frame (or the next word's block grows from an edge), revealing the
  next layout underneath. At least three in 20-30 s, between the colour flips; change direction every time.
- Colour flip: background and text colours swap on the beat; two or three ground colours in the whole clip, each
  with its own atmosphere (for
  letitedit: ink #161A1D, cream #F4EFE6, rust #C8653B; teal sparingly).
- The stressed word may recoil locally on the biggest slams; the camera and scene root stay still.

## Motion craft (`M.craft`; letitedit-motion section 10)
Keep the camera and scene root fixed during every reading hold. No continuous whole-frame shake, wobble,
rotation, zoom breathing or camera drift (`C.drift`). Type, UI and individual depth layers provide motion.
A deliberate transition may travel between compositions, then must settle exactly; it never oscillates under
a stretch. This fixed-frame choice overrides the generic motion skill's continuous-camera default.
Keep `C.impact` camera channels (`x`, `y`, `rz`, `s`) out of the rig. For a local hit or flash, gate it to
2-4 frames and reset it exactly; `decay` is a rate per second, not a duration in seconds.

- **Behind every word, a live ground:** ghosted giant outline type of the current line drifting, a slow glow, a drifting
  texture (dots or hatching), grain and a vignette (`C.scene`'s default). On a cream or rust ground the light tints
  rather than glows. A colour flip swaps in a second atmosphere in the new colour, never a flat fill.
- **Type in layers:** the stressed word in front, outline echoes of it stacked behind or below in steps, the small
  supporting line further back (`C.rig`, `C.text`); the type moves through the stack while the camera holds a fixed pose.
- **Reveals:** letters rise from the baseline inside masks (`C.play` rise, 1-2 frames between letters), slams arrive
  from 2-3x and blurred with a hard landing, a tracking burst for the name, a 3D flip for the turn word. A word's fill
  takes 8-12 frames; never a lone word typing for a second on an empty frame.
- **Between lines:** zoom through a letter of the last word into the next line's colour field, whip pans with motion
  blur, a diagonal wipe, a split or an iris on the turn; change the kind every time; a hard cut only on a slam.
- **Meta transitions (1-3 per clip, each a different kind):** through the real counter of a giant letter of the last
  word (an O, A, D, e or R alone or first in its word; `C.scenes` `letter`, `through` that letter's part) into the next
  line; a playhead sweeping across to cut to the line about the timeline (`playhead`); a click on a button or chip in
  the last line (the site's address) opening into the sign-off (`portal`). The other moves stay ordinary (whip, split,
  iris).
- **Hits:** the biggest stressed slams may get a local type recoil, a 6-14 px RGB split and a flash for 2-4 frames
  (under 0.6, never more than three flashes a second); a strike-through or a marker swipe (`C.highlight`) lands the turn.
- **The frame:** echoes, the supporting line or chips fill the lower half on every beat; every readable word inside the
  uncovered area (`C.safe()`), at least 44 px cap height.

## Sound
- `letitedit_music_write` (letitedit-sound section 6a): hip-hop (trap) or drive at 120 BPM (a beat every 15 frames),
  the drums written per lane so every slam lands on a beat: kick and clap on the stressed words, hats driving between,
  a half-beat stop before the turn, the drop on the turn word, the home chord with the last line. Dry and bright:
  `space` 0.1-0.2, `warmth` 0.2-0.35.
- A crisp hit under every stressed word, placed by its peak half a frame early: a short punch or a snare crack
  (attack under 10 ms, tail under 0.3 s), never a long boom; a bright zip on each transition's midpoint; a short
  riser into the last line; a hard stop or one final hit with the last word.
- The music ducks 3-6 dB under the hits. Finish at -14 LUFS / -1 dBTP; the review's sound-bed check passes (the sound
  has air above 5 kHz).

## Check before export
Check adjacent frames throughout every hold: no whole-frame shake, wobble or drift. Check a frame before and
after each hit; any local recoil/flash ends within 2-4 frames and leaves the reading frame still.
`look` at a frame on every beat of one bar and either side of each transition: a live ground behind the words,
the lower half in use, words inside the safe area, nothing clipped,
the stressed word the biggest thing, no frame longer than 2.5 s without a change.

## Must not
- Pictures, icons, emoji or footage; a bare colour field; dissolves or slow fades; more than three colours plus a
  rare fourth.
- Words off the beat; two moves fighting in one frame; text in the covered areas.
- Made-up numbers, users or quotes.
