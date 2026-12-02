# SaaS / App Launch Teaser: the recipe (made with code, no footage)

A 12-16 s vertical teaser (16:9 when asked) that launches a piece of software: a dark-mode product interface drawn in
code moves on springs, an animated cursor glides and clicks, each feature moves into view within a steady frame as a bold headline
names it, and every beat lands on a punchy synth hit. The person gives the product and what it does; nobody is asked
anything. The request supplies the product facts, copy and URL or call to action; this recipe supplies the structure.
The interface is drawn here. Where the person supplies their own picture or footage, show it inside the product
surface; with none, make a recognisable picture for the scene and show it inside the product, as illustration
without inventing evidence of the product working. Empty blocks and buttons are not product content.

Tools: `letitedit_project_new` (no footage: the project goes in the person's Videos folder); several short
`letitedit_code_scene` items, built with `M.craft` (below); `letitedit_music_write` for the track
(or a CC0 library song); `letitedit_assets` for the click, whoosh and hit sounds; `letitedit_voice` only if a voice
helps; `{op: look, id: saas-launch-teaser}`.

## How it's built
Build 4-5 beats over 12-16 s as connected code-scene items of about 2-4 s each including their transitions,
placed consecutively on the timeline. Each script uses the motion-craft kit (`C = M.craft`;
letitedit-motion section 10), never a flat 2D canvas: `C.scene` for every scene's live atmosphere; `C.rig` for real 3D
depth and a fixed camera pose for each composition (`C.rig`, `C.dof`); `C.card` for every panel, pane or bubble; `C.text` and
`C.play` for type (masked reveals, springs, stagger); `C.scenes` for the transitions between scenes, the meta ones
included (`dive`, `pullout`, `playhead`, `letter`, `portal`); `C.impact` and `C.flashLayer` for hits; `C.safe()` for
where readable text may go. Raw canvas drawing only inside a card (a waveform, a chart, a code line's caret), never
for the whole frame, and never a perspective projection of your own: the depth is `C.rig`'s.
- Reuse the product's colours, components and matching handoff geometry so this reads as one continuous world.
  Give each beat its own composition, dominant product surface and hero move: the same front-facing app panel
  behind successive headlines is a slideshow. Build only the populated views needed for that beat and transition; advance only
  the visible view and its incoming/outgoing overlap. Do not keep every feature's atmosphere, glass and blur running
  for the whole teaser.
- Keep each meta transition complete inside one item, with both its populated source and destination and the real
  `from` element. Match the adjoining item's boundary frame and camera pose to continue the move without a jump;
  splitting the render is not a reason to replace a dive/pullout with a cut or fade. Every item keeps the live
  background, depth-layered hero and foreground, the large centred composition and weighted motion below.
- Check one short item at full export quality before building the rest, then check both sides of every joined
  boundary. If a short item is still too costly to render, reduce duplicated/offscreen work while preserving those
  visible layers, depth and transitions; a small range preview alone does not prove the full-quality render works.
- Words that are only on screen (the name card, a closing line) are not spoken: they stay out of the brief's
  `must_keep` and `claims`, which are checked by ear; check them on the frames instead.

## Nothing false
- Every feature, number and claim comes from the person's words (or the product facts they give). No invented users,
  ratings, reviews, prices or dates. A feature that isn't named isn't shown.
- The interface is invented in the product's spirit: never a real company's name, logo, layout or a look-alike. The
  product's own name and colours may be used as given; its logo only as a file the person supplies, never redrawn.
- The visibly stylised, invented interface is the illustration. A persistent "Illustrated interface" subtitle is
  not part of this Look; mention that the UI is invented in the handover, unless the person asks for an on-screen label.

## Structure (12-16 s, 4-5 beats)
Map the request's copy to these beats before building. A 14 s, five-beat starting point is 0-2 / 2-5 / 5-8 /
8-11 / 11-14 s; for four beats combine two related feature moments. Keep the whole cut inside 12-16 s.
1. Hook: the request's problem or promise lands as a headline while the product wakes up; a close composition.
2. Main benefit: reveal a large perspective-tilted product surface with depth, its real supplied picture or footage
   visible inside it where available. Make the product action happen; separate supporting chips in depth.
3. Control or second benefit: move into a different feature composition (a detail with its surrounding content or a
   changed viewpoint). The cursor clicks and the product reacts on the same frame; name the benefit in 2-5 words.
   Show the affected content changing, with context before and after; no beat is a single flat shape or giant button.
4. Result or turn (optional fifth beat): show the consequence in a fresh composition and hero move, leading into
   the closing card. Do not repeat the full panel as another hold.
5. CTA card (last 2-3 s, also the fourth beat in a four-beat cut): product name, the request's URL or call to action,
   and only the supplied closing copy. Lay these out in separate grid rows with explicit gaps; supporting facts
   such as platform or licence get their own row. Keep the CTA readable through the last frame with gentle light or object motion inside a fixed frame.
   Light the CTA card with a moving rim or beam and soft depth shadows behind it; keep the copy clear of the light.
   Never invent an address, offer or claim; a name-only card does not fulfil a supplied CTA.

## The interface (one world)
- Near-black background (#0E1113) with panels (#161A1D), 1 px borders at 8-12% white, 12-16 px radius, a soft glow on
  the active element; text cream (#F4EFE6); two accents at most (the product's).
- Build connected feature views in `C.rig`, so features are places in the same product world. The main hero is a
  perspective-tilted product surface with visible side/depth separation, not a flat front-facing board of abstract
  bars. Every product surface shows real content: use the request's media where supplied, otherwise a picture made
  for this scene (a recognisable subject, setting and light, not abstract rectangles or placeholder bars). Carry that
  picture into previews, thumbnails and changed results where the product calls for them; populate rows and controls
  with meaningful labels from the request. Illustration may show a scene, never invented product facts or metrics.
  In at least two beats, place 2-3 labelled feature chips around the hero at different depths, with shadows, overlap
  and parallax. Their labels name supplied features only; keep them subordinate to the action and readable.
  Change the silhouette, scale or viewpoint with
  each beat; do not repeat that panel across the cut. Panels arrive on springs (5-10% overshoot, settled in
  0.35-0.5 s), staggered 40-80 ms (`C.play`).
- The cursor: a crisp arrow with a soft shadow, moving on eased curves (never linear), 0.4-0.7 s a move; a click is a
  120 ms press (the cursor shrinks 10%), a ring expanding from the tip, and the control reacting on the same frame.
- Zoom callouts: push to the control over 0.4-0.6 s (ease in-out), dim or blur everything else by 40-60%, a thin
  accent outline round the control; pull back on the next beat.
- Portrait composition at 1080x1920: centre the headline across the safe width, around y=300-550; centre the large
  3D hero around y=1000, spanning roughly 80-95% of the frame width and y=650-1450. Scale the feature view to fill
  that space after camera projection; a small app window with a tiny floating card above it misses this Look.
  Keep essential controls inside `C.safe()`. Use its centre for placement; it is a boundary, not a top-left anchor.

## Type
- Headlines: Inter or Geist 800-900, 2-5 words, 180-240 px on 1080x1920, centred in one or two lines, cream with one word in the accent colour; in
  with a 12-20 px rise and a 0.2 s fade, or a scale-snap from 108%; out before the next one lands.
- Essential UI labels at least 44 px cap height (about 62 px Inter at 1080x1920); smaller decoration carries no fact or
  action the viewer must read. Nothing inside the apps' covered areas (the top 12%, the right-hand 14% from 40-85%
  down, the bottom 20%).

## Motion craft (`M.craft`; letitedit-motion section 10)
Keep the camera and scene root fixed during every reading hold. No continuous whole-frame shake, wobble,
rotation, zoom breathing or camera drift (`C.drift`). Type, UI and individual depth layers provide motion.
A deliberate transition may travel between compositions, then must settle exactly; it never oscillates under
a stretch. This fixed-frame choice overrides the generic motion skill's continuous-camera default.
Keep `C.impact` camera channels (`x`, `y`, `rz`, `s`) out of the rig. For a local hit or flash, gate it to
2-4 frames and reset it exactly; `decay` is a rate per second, not a duration in seconds.

Every frame stacks three layers or more in one 3D world with a steady reading frame:
- **Behind:** a live atmosphere, never bare near-black (`C.scene`'s default with a slow teal and rust glow, a drifting
  perspective grid floor, ghosted giant type of the product's one-word promise at 5-8%, particles, grain, vignette).
  Give every beat one lighting move that reveals depth: a beam behind the hero, a glow travelling behind layered
  cards, or a rim sweeping its edge. Let the light separate foreground, hero and background; an even dark gradient
  and particles alone do not fulfil it. Plan the light's path with the hero move, including the lit CTA card.
- **The hero:** the interface as glass cards in real 3D (`C.rig`, `C.card` glass): the app window, a chat or command
  card in front of it, feature panels at different depths; soft layered shadows, a band of light sweeping across a card
  as it turns (`sheen`), what is behind softened (`C.dof`).
- **In front:** the cursor with click ripples (`C.cursor`), badges popping on springs ("Done · one undo step"), a burst
  ring on the click that changes the interface, near particles.
- **Between features:** travel through the clicked control into its feature, or pull out of a populated detail into
  its surrounding product. Keep live atmosphere behind the move. Never scale an entire scene into a box, or swing
  whole scene planes so their edges or black wedges become visible. Never the same move twice in a row, never a
  fade between unrelated cards. Inside a feature the camera holds still; UI actions, type, lighting and layered objects carry the motion.
- **Meta transitions, the product editing itself (1-3 per clip, each a different kind):** dive into the app's preview
  monitor or a timeline clip so it grows into the next feature (`C.scenes` `dive`, `from` that element); a playhead
  sweeping across the frame cuts to the next beat (`playhead`); a click on Send or a chip opens straight into the next
  scene (`portal`); to end, pull back out of the last feature to find it playing in the end card's app window
  (`pullout`). The element is on screen from the scene's start, at least about 40% of the frame wide, inside the
  uncovered area, showing a small version of what it grows into.
  Build these as populated source and destination scenes: pass the real preview/card element as `from` for a dive
  and the destination's containing screen as `from` for a pullout (motion section 10). A generic `zoom` or
  blurred whip does not fulfil a dive. Show the outgoing UI growing until its content fills the frame, then
  continue that content in the incoming feature. Every meta transition travels through a real product element
  belonging to the next beat: dive through its control or populated preview, or pull out of its detail. A playhead
  or portal only qualifies when it reveals that connected content, not an unrelated full-scene plate.
  Check the start, quarter, middle and landing frames, plus two dense in-motion frames (about 35% and 65% through).
  Match the content, crop and mask to the measured screen throughout the move: no exposed background plate,
  rectangular composite edge or inset of an entire scene floating over the next. Inspect the actual rendered
  handoff on your own full-quality render, including either side of joined items and those two dense frames per
  transition; a real `from` element alone does not prove a seamless result. Repair any edge or wedge before proceeding.
- **Hits:** on the click that changes the interface and on the name card, a light flash confined to 2-4 frames; a 4-8 px RGB split only on the name card's hit.
  Keep hit transforms off the scene root and camera; the clicked control or headline may respond locally.
- **The frame:** readable text and chips inside the uncovered area (`C.safe()`), the lower half always holding the
  interface, the chat card or chips; anything read at least 44 px cap height. Decoration may cross the edges.

## Sound
- `letitedit_music_write` (letitedit-sound section 6a): house or drive at 120-124 BPM, the drums written per lane:
  hats
  and a stab under the ask, the beat entering on the first big click or transition, a half-time bar for a breath, a
  snare build with a half-beat stop, the drop's downbeat on the name card, the home chord landing with the address.
  Dry and bright: `space` 0.1-0.2, `warmth` 0.2-0.35, `brightness` 0.7-0.85.
- Crisp, short effects, each on its moment and placed by its peak (half a frame early on a hit): a UI click on every
  cursor press, a soft tick on each chip or badge pop, a bright short whoosh (a zip, not a rumble) peaking on each
  transition's midpoint and stopping at its landing, one short riser (0.5-1 s) into the name card, a tight punch
  (under 0.3 s) on the two or three biggest hits only. No long cinematic booms.
- The music ducks 3-6 dB under the big hits and leaves them room (a rest or a stop on that beat). Finish at -14 LUFS /
  -1 dBTP; the review's sound-bed check passes (the sound has air above 5 kHz).
- A voice is optional: if used, short lines from `letitedit_voice`, captions small and low.

## Check before export
Check adjacent frames throughout every hold: no whole-frame shake, wobble or drift. Check a frame before and
after each hit; any local recoil/flash ends within 2-4 frames and leaves the reading frame still.
`look` at a frame from every beat and either side of each click and each transition: three layers in every frame,
the lower half in use, the cursor on the control it clicks, headlines
readable and inside the safe area, nothing overflowing a panel. No hold longer than about 0.8 s without visible
hero or product-action motion; background particles alone do not rescue a static repeated panel. Check
that the 4-5 settled compositions differ and the total is 12-16 s. Check recognisable content in every product
surface, 2-3 labelled chips with depth in at least two beats, one depth-revealing lighting move per beat, and no
single-shape beat. Inspect the two dense frames per transition on your own render for whole-scene boxes, plane edges
and black wedges. Inspect the final exported frame at full size
and phone size: URL/CTA present as requested, every line in its own row, no collision during the closing move.

## Must not
- A real company's interface, logo or name; made-up numbers, users or quotes; a feature the person didn't name.
- Light-mode UI, stock photos, emoji, memes, glitch as a style (scanlines, datamosh, constant jitter).
- A headline over the control being clicked; more than one headline at once.
