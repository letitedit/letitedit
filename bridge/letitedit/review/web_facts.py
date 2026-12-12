"""The review's check of facts from the web: which of research.md's facts are in the video, each with its source, and
any shown or said with another number than its source gives.

    check(facts, cues, captions=None, drawn=(), heard=True)  -> {'facts': [...], 'counts': {...}}
    findings(result, finding)                                -> the review's findings for it

A fact is research.md's line `- F1 | fact | claim: <exact name or number> | <source> | read <date>`
(letitedit.app.web_research.parse). Its claim is matched as brief_check matches a brief's claims: in the review's
transcript (said), the captions or the on-screen text (shown). Only a claim with a number and words around it can be
told apart from another number (brief_check's own rule). Shown as another number: 'wrong', a major finding. Heard as
another number in the review's transcript: 'listen', a minor one (a small speech model can mishear a number). heard
False (the review couldn't rely on its transcript): nothing is judged from speech.
"""
from __future__ import annotations

from letitedit.review import brief_check

STATES = ('in the video', 'wrong', 'listen', 'not used')


def check(facts, cues, captions=None, drawn=(), heard=True):
    rows = []
    cues = (cues or []) if heard else []
    drawn = [t for t in drawn or () if t]
    for fact in facts or ():
        claim = str(fact.get('claim') or '').strip()
        want = brief_check._claim_tokens(claim) if claim else []
        if not want:
            continue
        numeric = any(brief_check._number_token(t) for t in want)
        context = numeric and any(not brief_check._number_token(t) for t in want)
        said = brief_check._said_claim(want, cues)
        shown = brief_check._shown_claim(want, drawn) or (captions is not None and
                                                          brief_check._claim_hit(want, captions))
        state, where, at = 'not used', '', said[0] if said else None
        if context and (brief_check._shown_claim(want, drawn, wrong_number=True) or (
                captions is not None and brief_check._claim_hit(want, captions, wrong_number=True))):
            state, where = 'wrong', 'shown as another number'
        elif context and not said and (heard_as := brief_check._said_claim(want, cues, wrong_number=True)):
            state, where, at = 'listen', f'heard as another number at {heard_as[0]:.1f} s', heard_as[0]
        elif said or shown:
            state = 'in the video'
            where = ', '.join(filter(None, [f'said at {said[0]:.1f} s' if said else '', 'shown' if shown else '']))
        rows.append({'id': fact.get('id'), 'claim': claim, 'fact': fact.get('fact', ''), 'source': fact.get('source', ''),
                     'read': fact.get('read', ''), 'state': state, 'where': where, 'at_s': at})
    counts = {k: sum(1 for r in rows if r['state'] == k) for k in STATES}
    counts['unsourced'] = sum(1 for r in rows if r['state'] != 'not used' and not r['source'])
    return {'facts': rows, 'counts': counts}


def findings(result, finding):
    """The findings for a check() result, made with the review's own `finding(source, severity, what, at, evidence,
    fix)`: shown unlike its source is major; heard unlike it is minor (listen to confirm); in the video without a
    source link is minor."""
    out = []
    for row in (result or {}).get('facts') or []:
        evidence = f"research.md {row['id']}: {row['fact']} ({row['source'] or 'no source'})"
        if row['state'] == 'wrong':
            out.append(finding('web facts', 'major', f"{row['claim']}: shown as another number than its source gives",
                               row.get('at_s'), evidence, 'show the number the source gives, or take the claim out'))
        elif row['state'] == 'listen':
            out.append(finding('web facts', 'minor', f"{row['claim']}: {row['where']}; its source gives {row['claim']}",
                               row.get('at_s'), evidence, 'listen: if it is said as another number, fix or cut it'))
        elif row['state'] == 'in the video' and not row['source']:
            out.append(finding('web facts', 'minor', f"{row['claim']}: in the video with no source in research.md",
                               row.get('at_s'), f"research.md {row['id']}", 'add the page it came from to research.md'))
    return out
