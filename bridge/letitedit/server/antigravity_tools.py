"""The tool declarations as Antigravity can take them: smaller, saying the same calls. Antigravity only.

agy declares a session's tools smallest first while they fit a size budget and drops the rest without a word, so the
working tools (the longest) go first. Its sets (tool_profiles.ANTIGRAVITY) are therefore filled by bytes, and each
declaration is thinned:

    schema(full)           the same calls in fewer bytes: no titles, no "or null" beside an optional argument (an argument
                           is left out instead), no null or false defaults, no "additionalProperties: true"
    description(name, d)   the line or two a call needs; letitedit_guide('<tool>') keeps the whole text
    thin(tools, always)    a tools/list reply's tools, thinned; `always` are marked for agy to load at once
    size(name, d, schema)  the bytes agy stores a declaration as
    sizes()                {tool: bytes}, thinned, from antigravity_sizes.py (tools/antigravity_sizes.py writes it)

The tools themselves take what they took before: only what tools/list says is smaller.
"""
import json

from letitedit.server import antigravity_sizes, tool_docs_v2

ALWAYS = {'antigravity/alwaysLoad': True}

DESCRIPTIONS = {
    'code_scene':
        "A custom code scene saved beside a project, on a Code scene track. action: create (script registers "
        "M.block('custom', ...) with a frame function driven by t; html, css, params, at, duration, title, track), revise "
        "(scene_id; a whole script, html or css, or edits: [{old, new, in?}] exact replacements, each old found exactly "
        "once), source, status, versions, restore (revision), look (times or count: frames of the scene in place, page "
        "errors, a blank or still scene), render, save, favorites. behind_person=true also places the cut-out of the footage "
        "above the scene. create and revise return a look. Animation the browser runs by itself does not follow the playhead "
        "or export. Before the first scene read letitedit_guide('code_scene'), and letitedit_guide('motion') for the page's "
        "helpers.",
    'look_check':
        "A Look's sources and device decisions read against the current timeline (punchins, sound_accents, shot_sources, "
        "stickers): missing, stale or weak evidence is major. A library Look returns measured false and needs no receipts. "
        "decisions saves a byte-bound receipt; video measures the export against a measured Look's reference (pace, "
        "grade_likeness, sound_shape). Long files and the whole result are named by path.",
    'timeline_apply':
        "Change a project: edit ops by id (`changes`), a whole script, or Python `code`. The changes run in order, each on "
        "the timeline the ones before it left (ids stay the same); the list is one undo step. Every change is checked before "
        "anything is written: a refused apply names the op, the field and what it takes, and writes nothing. dry_run says what "
        "would change. Returns what changed, and words on screen held shorter than their reading time. With check, `after` is "
        "the script of the changed tracks the ops name. letitedit_guide('ops') has every op.",
    'try':
        "Versions of an edit on scratch copies, lined up by time, words or clip: frames side by side, words, loudness, one MP4 "
        "of them back to back. The project stays as it is. versions: [{label, changes | code}]; start_s and end_s (timeline "
        "seconds, together) or align: {range: [start_s, end_s]} line them up on that span. joins=True: the words heard and the "
        "problems at every join of each.",
    'timing':
        "Timing, motion and rhythm of a project or a video file as pictures and numbers, frame-accurate; nothing is edited. "
        "view: 'map' (shots, motion, camera, speech, beats, captions; each cut's offset from the beat and the action), 'slow' "
        "(1-3 s frame by frame, with motion and the likely eye position), 'cuts', 'speech', 'joins', 'sync', 'trajectory', "
        "'meaning', 'emotion' (raw footage; options.moods = {name: meaning}).",
    'review_bundle':
        "One export reviewed end to end: pages of the whole video, frames at key and flagged moments, the transcript, the "
        "gate's measurements, the project's checks, the brief's must-keep/must-avoid/claims/ending, an optional critic, one "
        "verdict (blocked / revise / incomplete / ready), what was not checked, for_you and rounds. render='preview' | 'final' "
        "(with project=) exports the timeline first and reviews that file; final_of: the reviewed preview a final is checked "
        "against. review_order says whether the critic ran.",
    'check_range':
        "Render a range of a project with its sound (start_s, duration_s, width): MP4 path and a filmstrip (frames). "
        "joins=True: the words heard on the render and the problems at every join, and the sound at every clip edge (edges).",
    'skill':
        "The letitedit skills, word for word. sections: ['letitedit-fine'] (a whole skill), ['letitedit-fine#2'] (a section) or "
        "['letitedit-modes/references/story-vlog.md'] (a reference file), in parts this app can show: '...@2' is part 2, and "
        "each reply names the next call. index: skill names: each one's sections, a line each.",
    'motion':
        "Motion clips rendered on this PC: animated titles, lower thirds, quotes, word captions, count-ups, bar charts, steps, "
        "location tags, callouts, chapter and end cards, stingers, or your own HTML/CSS/JS; preview stills, or a .mov with "
        "alpha (a {motion: ...} timeline item in the project's Look). action='shaders' lists the canvas helpers.",
    'caption_readability':
        "Glyph contrast of captions on native 360px frames. inverted_then_white uses the Look's colour policy, or 3:1 without "
        "one; apply saves one colour per caption and a receipt without changing shape or motion. Burned-in caption tracks: per "
        "cue, the contrast with the picture just outside its edge (native). Captions baked into a layer: supply video.",
    'fix':
        "Repaired copies of the part of a source a clip uses (night: denoise and brighten; shake: stabilise; punch: 2x punch-in "
        "that can follow the subject; voice: enhance), applied as a {fix: ...} effect on the clip; a list of clips or a whole "
        "track in one call and one undo step; revert, list; before/after measures.",
    'bin':
        "Markers and picked subclips stored in the project, read or written. add: subclips [{file, in, out, name, note, color, "
        "folder}] and markers [{at | start, end?, text, color?}]; remove: marker ids or names. Without arguments: everything "
        "there now.",
    'check_audio':
        "Loudness of a project's mix or a range of it: integrated, range, peaks, readings every_s, music vs voice (stems; on by "
        "default with a Music track), quiet stretches (quiet_lu) and tones (sustained whistle-, whine- or howl-like sounds).",
    'match_shots':
        "Match clips to a reference clip's exposure, white balance and gentle tone (ids, its scene or track): an editable Color "
        "Grading effect per clip, before/after frames and differences; proposes first (apply=True or plan_id writes).",
    'caption_fit':
        "Lay out a project's captions so every word reads: line breaks, grouping, size and a place clear of faces, other text, "
        "platform buttons and protected regions ('phone': Shorts, TikTok and Reels). Finds words that run together. Returns "
        "changes, violations with times, before|after crops and what it could not solve; apply=True writes.",
    'export':
        "Render a project to MP4 in the background (preset, loudness, true_peak, start_s/end_s, platform, bitrates): a job id "
        "and the credit lines the video owes. preview=True: drawn smaller with the final's sound. wait_s waits and answers with "
        "its status. An unchanged export may copy a verified earlier file.",
    'hooks':
        "Opening candidates for a project (a moment with in/out, 2-3 text options, approach, why), distinct and not shown before; "
        "more, previews, mark. add: [{from | id | source: {clip, in, out}, text: [1-3], label?, approach?, why?}]. Swap one in "
        "with {op: hook}.",
    'export_job':
        "An export job's status; wait_s waits. A finished one comes with a sheet (sheet_every_s), picture_change (shot lengths, "
        "still stretches), sound_change (loudness over time), tones and credits; a copied one skips the first three unless "
        "asked.",
}


def description(name, text):
    short = name.removeprefix('letitedit_')
    if short not in DESCRIPTIONS:
        return (text or '').replace('\n\n' + tool_docs_v2.PROJECT_READ, '').strip()
    said = DESCRIPTIONS[short]
    return said if 'letitedit_guide(' in said else f"{said} Full text: letitedit_guide('{short}')."


def schema(full):
    """A JSON schema that takes the same calls, an optional argument's null apart (it is left out instead)."""
    if isinstance(full, list):
        return [schema(item) for item in full]
    if not isinstance(full, dict):
        return full
    out = {}
    for key, value in full.items():
        if key == 'title' or key == 'default' and (value is None or value is False) or \
                key == 'additionalProperties' and value is True:
            continue
        if key in ('properties', '$defs'):              # names, not keywords: a property may be called title
            out[key] = {name: schema(item) for name, item in value.items()}
        elif key in ('default', 'enum', 'const', 'examples', 'required'):
            out[key] = value
        else:
            out[key] = schema(value)
    rest = [item for item in out.get('anyOf', []) if item != {'type': 'null'}]
    if 'anyOf' in out and len(rest) < len(out['anyOf']):
        del out['anyOf']
        out = {**rest[0], **out} if len(rest) == 1 else {'anyOf': rest, **out}
    return out


def _sorted(value):
    if isinstance(value, dict):
        return {key: _sorted(value[key]) for key in sorted(value)}
    return [_sorted(item) for item in value] if isinstance(value, list) else value


def size(name, text, parameters):
    """The bytes agy stores a declaration as (its mcp/letitedit/<tool>.json: compact JSON, <, > and & escaped)."""
    said = json.dumps({'name': name, 'description': text, 'parameters': _sorted(parameters)}, separators=(',', ':'),
                      ensure_ascii=False)
    for char in '<>&':
        said = said.replace(char, f'\\u{ord(char):04x}')
    return len(said.encode('utf-8'))


def thin(tools, always=()):
    out = []
    for tool in tools:
        tool = tool.model_copy(update={'description': description(tool.name, tool.description),
                                       'input_schema': schema(tool.input_schema)})
        if tool.name in always:
            tool = tool.model_copy(update={'meta': {**(tool.meta or {}), **ALWAYS}})
        out.append(tool)
    return out


def sizes():
    return antigravity_sizes.SIZES


def edit_reply(result):
    """A long unattended edit reply on disk, read with the stage's bounded file tool. The edit is never repeated.

    Keep pictures inline and the error flag intact. The caller records the original result before this wrapper,
    so durable completion records retain the edit's actual outcome.
    """
    from mcp.types import TextContent
    from letitedit.app import antigravity_reading
    from letitedit.server import compact_reply

    texts = [part.text for part in result.content if part.type == 'text']
    if sum(antigravity_reading.reply_bytes(text) for text in texts) <= antigravity_reading.PART:
        return result
    try:
        saved = compact_reply.write_detail('antigravity-edit', {'text': texts,
                                           'structured_content': result.structured_content, 'is_error': result.is_error})
        note = ('The edit reply is saved in full; read every part before relying on it. Do not repeat the edit to read '
                f'its reply. Read: letitedit_stage_read(path={json.dumps(saved)}).')
    except OSError:
        note = ('The edit returned a long reply, but its full text could not be saved. Do not repeat the edit: '
                'its outcome has not been read. Check the project with letitedit_timeline_read before continuing, '
                'and report that the full reply could not be read.')
    return result.model_copy(update={'content': [TextContent(type='text', text=note),
                                                *(part for part in result.content if part.type != 'text')],
                                     'structured_content': None})
