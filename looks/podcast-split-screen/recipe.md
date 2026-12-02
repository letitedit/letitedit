# Podcast clip: the recipe

A vertical clip (25-60 s) of one stretch of a conversation filmed on two or three cameras - a podcast, an interview,
two people on a couch - cut the way the big podcast clip channels cut: the speaker full frame, a hard cut at nearly
every change of speaker, a 50/50 split when they go back and forth, the wide for a reset or a big laugh, punch-ins on
the punchlines, quick cutaways to the thing being talked about, and big animated captions that live inside the
picture in each speaker's colour. The interview rules in letitedit-modes (interview-podcast) come first: an excerpt
stands alone, its meaning stays the speaker's, no reordering that changes an answer. Evidence tags are explained in
letitedit's `looks\SOURCES.md` (optional reading).

## What makes it this Look (check each on the export)
- **Pacing:** the picture never sits still for long: a new angle about every 2-5 s, cut on the change of speaker,
  never over about 6 s on one framing. Pauses trimmed tight (about 0.35 s); every trim hides behind an angle change.
- **Angle grammar:** the active speaker solo, full frame, is the default; the 50/50 split (one person above the other)
  for quick back-and-forth and for a listener's reaction while the other talks; the wide two-shot for a reset, a pause,
  crosstalk and a big laugh; a punch-in (scaled about 1.2-1.4 relative to the standing solo crop, a cut, not a zoom move) on a punchline or a
  laugh. The cycle repeats: solo, split, solo, punch-in, wide.
  With three cameras, the third camera's picture appears full frame for a reset every few beats: 3-4 separate
  resets in a 40-50 s clip, spread through it, about 1.2-2 s each. Its voice alone does not count. Use the largest
  useful two-person crop filling the portrait frame; never a thin landscape band over blurred fill. If both faces
  cannot fit, use a full-frame crop of the third camera on the active speaker with room/gesture context; call that
  a third-camera crop, not a two-shot. Keep whole faces. Never replace these resets with the singles or a split.
- **Cutaways:** when they name something concrete (an object, a place, a creature, a number), a quick cutaway of it
  (0.8-2 s) with the voice running under it: their own footage of it first, then a picture of the real thing, a drawn
  graphic, a stamp or a sticker. About one every 6-10 s, never over a laugh or the punchline.
- **Captions built into the video:** big, bold, upper case, 2-4 words a cue, at most two lines, never a lone
  conjunction. A speaker-coloured word pulse and a short animated speech bracket belong to the picture: the
  bracket reaches from the speaking pane to the seam in a split, follows the lower third in a solo and rides the
  punch-in a touch bigger. The whole phrase stays readable; no moving active-word box or subtitle band.
- **Topic bar:** the clip's question or topic on a plate at the top for the opening, with motion of its own: it drops
  in on a spring, a light sweeps across it, and it slides up into a slim tag after the first few seconds.
- **Colour and light:** natural, the cameras matched so the cuts don't jump in colour.
- **Sound:** the voices first, levelled to match, room tone in the gaps; a short, dry pop or tick under a cutaway or a
  stamp at most; no music under talk.

## 1. Pick the excerpt
- One thought, self-contained: no dangling "it/that/he", no "like I said" [modes]. Both people speak in it, with at
  least one real reaction. Start on the strongest line or a question the clip answers [EDS: strongest quote in the
  first 3 s]; end on the punchline or the line where the voice resolves, then cut [EDS, modes]. `letitedit_words` and
  `letitedit_search` find it.
- Never join parts of different answers into a new sentence or drop a "not" [modes]. Laughs stay.

## 2. The cut (angles)
- Line the cameras up by their sound (`letitedit_sync`). Who speaks when: `letitedit_speakers(files=[the wide or the
  clearest angle], count=2, words=True)`; name the ids.
- `{op: multicam}` with every angle (`shows`: who each sees, both people for the wide) and that speech: the speaker's
  single for their turn, the wide for quick turns (`quick_s` about 2), pauses (`reset_s` about 1.5) and laughs,
  listener reactions in long turns (`reaction_every_s` about 6, `reaction_s` about 1.5), `min_shot_s` about 1.2,
  `max_shot_s` about 5. The main track carries the clearest two-voice sound, uncut; `pins` force an angle where the
  rules pick wrong.
- Before the rough cut, put the angle changes in the story plan: final time range, source camera and source range,
  layout (`solo`, `split`, `third-camera reset`, `punch-in`, `cutaway`), crop and reason/anchor word. Reserve the
  third-camera resets and distinct punch-ins explicitly; automatic speaker switching alone does not place them.
  At the finish reconcile this list with visible topmost timeline items, not the audio source or a hidden base.
- **The split:** where the op put a quick back-and-forth or a reaction, turn that stretch into the 50/50 split: both
  singles at the same moment, each cropped around the face into its half (1080x960 each; letitedit-layers,
  picture-in-picture), the person who spoke first on top. The panels meet at y=960 on a 1080x1920 frame, with only
  a fine dark divider (0-12 px), not a permanent black caption band. Compose faces clear of the seam and its speech
  captions (eyes about 40% down the top half, 45% down the bottom). Keep the wide (the third
  camera) for resets, pauses and the big laugh. With only a wide shot, the singles are crops of it
  (`letitedit_reframe(project, keep=['face'], offers=['split'], offer_scope='item', apply=True, choose={'*':
  'split'})` for the split).
- Each solo: reframe to 9:16 on the face (`letitedit_reframe` with `keep=['face']`), eyes about a third down.
- **Punch-ins:** choose 3-4 emphasis words, punchlines or laughs in a 40-50 s clip (about one every 10-15 s).
  Cut to a second, visibly tighter 1.2-1.4x crop relative to that person's standing solo crop from the anchor word;
  hold about 0.6-1.5 s, then back out at the next angle change. Split-to-solo is not a punch-in. Record both crop
  rectangles/scales so a repeated solo cannot pass for one; keep the eyes and face whole, no animated zoom move.
- Check every frame of the cut with `letitedit_check_frames` (`every_s=1`): a face whole in its frame or pane, never
  in the seam; a new angle at least every 6 s.
- Match the cameras (`letitedit_match_shots`); leave the grade natural.

## 3. Cutaways
- From the words (`letitedit_words`), list each concrete thing named; pick the ones the story leans on.
- For each, in this order: the person's own footage of it (`letitedit_search` or `letitedit_find_ranges` in their
  footage folder), a picture of the real thing (`letitedit_real_picture`), a drawn graphic (`letitedit_graphic`), a
  stamp, an emoji or a sticker (`letitedit_assets`). Placed with `{op: popups}` on the word (`entries`: `words`, the
  asset, `hold_s` 0.8-2), full frame or as a card over the speaker, the voice running under it.
- When the footage has no matching b-roll, make the missing cutaway as drawn or made illustration: a graphic,
  code scene, or `letitedit_real_picture` of a named object. Illustration explains what they describe; it is not
  presented as recorded evidence of the event. Missing object footage does not mean omitting the cutaway.
  Follow any explicit restriction the person places on illustration and report a remaining conflict with this Look.
- A drawn cutaway is a short scene, not a static object on a flat card. Read letitedit-motion and letitedit-graphics;
  build with `M.craft` (`const C = M.craft`): a quiet live background (`C.atmosphere`), a hero on a depth-separated
  plane (`C.rig`, `C.card`), a foreground accent and a small camera move with parallax. The named action visibly
  happens on its word (a part lifts out, a creature reaches or bites); one focal action, with time to read it.
  Design an entrance and exit that hand between the footage and the drawing: e.g. a shape-matched expanding mask
  into the object, then its moving edge wipes back to the face. Use the kit's transitions where they fit; never
  leave a frozen tail or just fade a still illustration. No whoosh is required. In a 1.5-2 s insert, allow about
  0.2-0.3 s in, 0.9-1.4 s for the action/read, 0.2-0.3 s out; simplify rather than cram a long scene into it.
- Never over a laugh, a reaction or the last line; never two in a row without a face between them.

## 4. Captions built into the video
The positions and sizes below are this Look's taste defaults, not the person's explicit choices. The seam is a
design anchor for a split, not a fixed coordinate to preserve at the expense of readability. Adjust the picture,
cue grouping or lettering yourself when needed; keep faces, the named object and platform controls clear. Resolve
creative choices without asking the person. Only a separate instruction they actually gave is their restriction.

- Caption tracks per speaker and layout, from that speaker's words on the timeline (`letitedit_words(project=...)` split by
  the speaker labels): `{op: captions, track: 'Captions - <name>', cues: [{start, end, text, words: [[w, t0, t1],
  ...]}], animate: karaoke, style: {fill: light, highlight: speaker_N, uppercase: true, size, position},
  max_chars: 18, max_lines: 2}` - the word being said takes the speaker's colour and a small size pulse, with
  the whole phrase visible (`speaker_1` yellow for the
  person on top or on the left, `speaker_2` cyan for the other, the same colour for the same person every time).
  Cues of 2-4 words, each up at least about 0.6 s; a lone word joins its neighbours unless it is a sentence of its own.
  Never leave AND, BUT, OR or another conjunction on its own cue or stranded at a line end: regroup it with the
  words it connects, keeping every spoken word. At most two rendered lines, preferably one. Animated captions
  wrap by pixel width; max_lines alone does not clamp the graphic. Regroup cues, adjust max_width or gently
  adjust size, then inspect the actual lettering rather than shrinking everything to force one line.
- Make one complete captions call for each speaker/layout group, with unique names such as `Speech 1 - split`,
  `Speech 1 - solo`, `Speech 1 - punch`. Put only that group's cues on it, at their final timeline times; gaps keep
  them in place. A captions call replaces its named track. The operation takes `position`, `size` and `pop_scale`
  from the call's `style`; fields on individual cues do not override them. Split a phrase at a layout change on a
  word boundary, without duplicating or dropping words; never let a seam-position cue linger over the next solo.
- Split style: start at `position: 0.5`, on the seam, centred across both panels; solo/reset/cutaway style: keep the solo's
  lower-third position (about 0.70-0.76, checked against faces and phone buttons). Punch style: same solo position,
  `size` about 10-15% larger than the solo's actual size so it rides the tighter crop. Use one common bold typeface
  and the same speaker colours across every group. Use built-in `karaoke`: all words visible, the active word
  coloured with its built-in small pulse, no background box. `pop_scale` affects only `pop`, so it does not tune
  this pulse. Do not switch to word-by-word reveals.
- Give this family its **speech bracket**, made with the existing `letitedit_graphic` custom-code option on a
  transparent overlay, behind the lettering. Draw two short speaker-coloured corner strokes at the phrase ends,
  not a full-width rail or opaque caption band. On a split phrase's arrival the strokes extend from the speaking
  pane toward the seam (from above for the top speaker, below for the bottom), ease out and settle in about
  0.15-0.2 s; hold still for reading, then retract over about 0.1 s before the cue ends. On solos/resets/cutaways,
  the same bracket closes around the lower-third phrase; on punches it grows with the cue's 10-15% size lift.
  Use the cue times and measured text bounds for the strokes, with breathing room around both lines and the
  karaoke peak. One overlay per speaker/layout group can draw these timed strokes; it must not duplicate the
  caption words. The pane-to-seam handoff is the Look's motion signature, not a box chasing every word.
  No competing claim plate on the split seam.
  Never over a face or in the bottom fifth [CPD]. Check split, solo and punch samples plus each layout boundary
  on export frames, including bracket entrances and the karaoke peak; no lone conjunctions or three-line cues.
  A global caption-fit pass must not collapse the layout groups into one position or size.

## 5. On screen
- `title_bar`: the question or topic in five words or fewer, from the first frame: large on a plate (ink #161A1D or
  rust #C8653B, a soft shadow), the word that matters in the other accent colour. Give it motion: a drop on a spring
  in the first frames, a light sweep across the plate around 1.5 s, then at about 3-4 s it slides up and shrinks into
  a slim tag at the top edge for the rest of the clip (or leaves). It is also the hook text (apply the hook with
  `text: null`). A custom graphic (`letitedit_graphic`) draws this if the popup's entrances aren't enough.
- `name_tag`: each person's name at their first words, 2-4 s, only if the request names them and allows it.
- `reaction_sticker` for a real laugh or gasp, small, beside the laughing face, at most twice.

## 6. Sound
- Level both speakers (`{op: level}`) so neither is quieter; room tone in the gaps; no music under talk [EDS, modes].
- A short dry pop or tick (under 0.3 s, `sfx.gain_db` about -16) on a cutaway's or a stamp's arrival, at most; no
  whooshes on cuts. Finish at -14 LUFS.

## 7. Hook and ending
- The strongest line first, on the speaker's own solo with the topic bar over it. End on the last word of the
  punchline, on the face that says it or the listener's reaction to it, at most a second after it [JH, modes]. No
  "follow for more" card.

## Avoid
- A layout that sits still: one framing held past about 6 s, or a whole clip in the split.
- Plain captions on a band, one colour for everyone, captions over a face or in the bottom fifth, one-word flashes.
- Cutaways that cover the laugh or the punchline, or that show something they didn't name.
- Zoom moves and whooshes between angles: the punch-in is a cut.
- Quoting words that weren't said, a title that claims something the speakers didn't, or an answer shortened so it
  says something else.
