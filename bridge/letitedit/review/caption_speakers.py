"""Check caption styles against independently attributed source lines in the audible edit."""
from collections import Counter, defaultdict

from letitedit.review import brief_check


# A measurement is of most of a line. A few words at its edge can be the other person's.
DRAWN_SHARE = .5


def _coverage(detail):
    return {'state':'not done','detail':'Could not check: '+detail}


def _mapping(votes, exclude):
    """One vote per source line. The line being judged cannot establish its own colour."""
    counts = defaultdict(Counter)
    for key,(speaker,colours) in votes.items():
        if key != exclude and len(colours)==1:
            counts[speaker][next(iter(colours))] += 1
    owners = {}
    for speaker,counts_for_speaker in counts.items():
        colour, count = counts_for_speaker.most_common(1)[0]
        if count < 3 or count < 3*(sum(counts_for_speaker.values())-count) or colour in owners:
            return {}
        owners[colour] = speaker
    return owners if len(owners)>=2 else {}


def compare(captions, projected, deaf=None):
    from letitedit.review.review_bundle import _finding
    if not captions:
        return [], _coverage('no readable drawn captions')
    if not projected or (deaf or {}).get('whole'):
        return [], _coverage('no project speaker record or no audible speech')
    notes, checked, eligible, reasons, by_frames = {}, set(), [], Counter(), {}
    votes, declared, drawn = {}, defaultdict(set), defaultdict(Counter)
    def note(at, r):
        if not (r and r.get('by')=='checked' and r.get('contradiction') and
                (r.get('measurement') or {}).get('sure') and r['measurement'].get('id') != r.get('id')):
            return
        key = (r['file'],r['from'],r['to'])
        if key not in notes:
            measurement = r['measurement']['id']
            issue = _finding('project','minor',f'Checked speaker {r["id"]} disagrees with measured {measurement} on “{r["text"]}”.',
                             at,f'Source {r["from"]:g}–{r["to"]:g} s. The log retains both assignments.',
                             'Check the recorded frames and listen to the source line.')
            notes[key] = dict(issue,check='caption_speaker')

    for at, row in projected.contradictions():
        if not brief_check._inside((at,at+.1), (deaf or {}).get('unheard')):
            note(at,row)
    for cap in captions:
        intervals = cap.intervals or [(cap.start,cap.end)]
        if any(brief_check._inside(interval, (deaf or {}).get('unheard')) for interval in intervals):
            reasons['unheard speech'] += 1
            continue
        per_word = [projected.lines(a,b) for a,b in intervals]
        rows = [row for word in per_word for row in word]
        for r in rows:
            note(cap.start,r)
        for (a,b),word in zip(intervals,per_word):
            if cap.colour and len(word)==1 and word[0] and 'from' in word[0]:
                r = word[0]
                drawn[r['file'],r['from'],r['to'],r['id']][cap.colour] += b-a
        if not rows or any(not r or not r.get('sure') or r.get('contradiction') for r in rows):
            reasons['missing, unsure or contradictory line'] += 1
            continue
        keys = {(r['file'], r['from'], r['to'], r['id']) for r in rows}
        if len(keys)!=1 or len(cap.speaker_ids)>1:
            reasons['caption crosses source lines or speakers'] += 1
            continue
        key = next(iter(keys))
        expected = key[-1]
        by_frames[key] = rows[0].get('by') == 'checked'
        line = brief_check.words(rows[0]['text'])
        phrase = brief_check.words(cap.text)
        if not phrase or not any(line[i:i+len(phrase)]==phrase for i in range(len(line)-len(phrase)+1)):
            reasons['drawn words do not identify that source line'] += 1
            continue
        if not cap.colour:
            reasons['no readable speaker colour'] += 1
            continue
        if cap.style_speaker:
            declared[cap.colour].add(cap.style_speaker)
        votes.setdefault(key, (expected,set()))[1].add(cap.colour)
        eligible.append((key,cap))
    found = list(notes.values())
    known_speakers = {k[-1] for k in votes}
    if len(known_speakers) < 2:
        return found, _coverage('fewer than two surely identified speakers on captioned lines'
                                + (f' ({reasons.most_common(1)[0][0]})' if reasons else ''))
    if len({c.colour for _,c in eligible}) < 2:
        return found, _coverage('caption styles do not separate the speakers')
    reported, right, problems = set(), Counter(), []
    distinct = {next(iter(ids)) for ids in declared.values() if len(ids)==1} & known_speakers
    for key,cap in eligible:
        speaker = key[-1]
        if len(drawn[key]) > 1:
            # A line drawn in two colours may hold a second voice that the line's one measurement can't tell apart.
            reasons['one line drawn in several colours'] += 1
            continue
        if drawn[key][cap.colour] < DRAWN_SHARE*(key[2]-key[1]):
            reasons['only part of a line is drawn'] += 1
            continue
        # Explicit owners are useful even in a short cut, provided the visible styles distinguish two people.
        if cap.style_speaker:
            owner = (cap.style_speaker if len(distinct)>=2 and cap.style_speaker in distinct
                     and declared[cap.colour]=={cap.style_speaker} else None)
        else:
            owner = _mapping(votes,key).get(cap.colour)
            if declared.get(cap.colour) and declared[cap.colour] != {owner}:
                owner = None
        if not owner:
            reasons['style ownership is ambiguous'] += 1
            continue
        checked.add(key)
        if owner == speaker:
            right[owner] += 1
            continue
        if key in reported:
            continue
        # A voice measurement can be wrong (a reply inside another's sentence, word times that drift) and, without a
        # stored owner, the colour may mean something else: the critic decides. Only checked frames hold a video back.
        severity = 'major' if cap.style_speaker and by_frames[key] else 'minor'
        what = 'identifies' if cap.style_speaker else 'is otherwise used for'
        problem = _finding('project',severity,f'Caption colour {what} {owner}, but {speaker} says “{cap.text}”.',
                           cap.start,f'Source {key[1]:g}–{key[2]:g} s; '
                           + (f'the log has {speaker} there, checked on frames.' if by_frames[key] else
                              f'{speaker} is measured from the sound, not checked on frames.'),
                           f'Change the colour of {cap.item}, or, when frames show somebody else speaking, put the '
                           'checked speaker on that line in log.json (by: checked, with those frames).')
        problems.append((owner, dict(problem,check='caption_speaker')))
        reported.add(key)
    # Owners that are mostly wrong, or never right, use other IDs than the log does now (a new measurement, another PC).
    if 2*len(reported) >= len(checked) > 0:
        return found, _coverage("the styles' owners do not match the log's speaker IDs")
    found += [problem for owner, problem in problems if right[owner]]
    if not checked:
        return found, _coverage('caption styles do not consistently separate the recorded speakers')
    detail = f'{len(checked)} source lines compared'
    if reasons:
        detail += '. Could not check '+', '.join(f'{n} ({reason})' for reason,n in reasons.items())
    return found, {'state':'done','detail':detail}
