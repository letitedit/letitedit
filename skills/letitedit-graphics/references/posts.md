# Posts on screen: a tweet, a Reddit post or a news article shown in the video (letitedit-graphics section 3)

Read before the first post in a video. These are ideas and starting points, not a fixed look: the person's own words
win every time ("make it dark", "shorter", "highlight it as I read it", "keep the likes"), and with no words about it
the choice is yours, made for this video.

## Getting the post

- **Only real posts, as published.** A pasted link is used as it is. Asked to find posts ("grab some tweets about
  ..."), search the web for real posts and take them from their links; never write, reword, shorten or invent a post,
  and never draw one by hand. Draw it with `letitedit_real_picture(action='post', url=..., project=..., post={...})`:
  no sign-in: an X post as X's own embed draws it; a Reddit post or a news article as a plain card of its own title,
  author and (for an article) site, date, summary and picture. A post or page that can't be had (deleted, protected,
  private, refused) comes back `skipped` with the reason: tell the person in one line and carry on with the others
  [OURS].
- **What comes back, to use as you like:** the picture (light or dark, with or without the button row, the avatar or
  the date), the post's text, author, handle and date, and the box of every word, line, the avatar, name, handle and
  date as fractions of the picture. `highlight` marks words on the picture (`style` marker, underline or box, any
  `colour`); `variants` gives more pictures of the same post with other words marked (`'lines'`, `'words'` or your own
  phrases) to swap as the talk moves on [OURS].
- **Credits:** the post keeps a record and its credit line (author, handle, date, link) shows in the export and the
  review like any real picture. The post belongs to its author; showing it in commentary is common, and whether to post
  the video is the person's call. A private individual's handle or face can be blurred on request (the record's
  `parts.handle` and `parts.avatar` boxes, mapped to the frame, with the `aim` op) [OURS].

## Ways to show it (pick for this video; mix freely)

- **One worked example** (approved as a look, not as the only one): a light card without the button row, the line the
  speaker is talking about marked in yellow, popping in (`{op: fx}`, kind `popup`, the picture as `asset.image`, `in`
  pop, `out` shrink) just after the line that introduces it, about three-quarters of the frame's width, below the face
  and clear of the platform's covered areas, held while the speaker talks about it [OURS].
- **Other ways:** dark card; a shorter hold (the line that matters read once is often enough); a slide or fade
  entrance; cards stacked one after another for several posts; a push-in on one line using its box
  (`detail: true` on the zoom); the text quoted as a caption or kinetic words instead of the card; a highlight that moves line by line or phrase by phrase as the
  speaker reads it (the variants as one pop-up after another at the same `x`, `y` and `size`, the first with the
  entrance, the last with the exit, the middle ones `in` and `out` `none`, each starting on the word that begins its
  part, times from `letitedit_words`) [OURS; GEN].
- **Reading time:** for words the viewer is meant to read, about words / 3.5 + 0.5 s (letitedit-captions), counted only
  for the part that matters; the rest of the post can be seen without being read [GEN].
- **From the picture's boxes to the frame:** a pop-up's longest side is `size` x the frame's shorter side, centred on
  (`x`, `y`) as fractions of the frame. With the card w x h on screen, its left edge is x * W - w/2 and its top y * H -
  h/2; a box [bx0, by0, bx1, by1] sits at left + bx0 * w ... top + by1 * h [OURS].
- **Check it like any graphic** (section 6): at feed size, mid-entrance and held, against faces, captions and the
  platform's covered areas (`platform='phone'`) [OURS].
