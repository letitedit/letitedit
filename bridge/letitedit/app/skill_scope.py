"""Which `##` sections of each letitedit skill a New video sub-step's copy carries: the data of stage_start's
`substep_scoped_skills` switch (on by default; letitedit.app.stage_start reads it, on sub-step starts only).

SKILLS, per skill:
- body_sha1: the SKILL.md body (after its frontmatter, LF line ends) the entries were checked against. When the file
  says anything else, none of the skill's entries act and it is attached in full: an edited skill is never scoped by
  entries written for its old text. After editing a skill, check its entries against the new text, then set the new
  hash (stage_start.body_sha1 prints it; test_session_side_cuts names each skill that no longer matches);
- assessed: the sub-steps whose need of each section was checked. A sub-step outside this list keeps every section;
- sections: per section heading (matched by its name: its number and a closing parenthesis left out), the sub-steps
  that need it. Each assessed sub-step not named gets the heading and one line instead, saying why and where the whole
  section is. A section not listed is attached wherever the skill is, and so is the text before the first `##`.

Widening the scoping is adding entries here; stage_start's code stays as it is. The entries came from reading every
section against what each sub-step does (the sub-steps' work in letitedit.app.substeps, the skills' own When and
Check lines); a section was listed only where no sub-step left out could need it, and kept wherever unsure. Rules
that hold to the export, honesty, faces, licences, safety, the brief's must-keep and claims stay everywhere.

WHY: an optional line, per skill and section, a sub-step without it reads; without one the line names the sub-steps
that use the section.

ATTACH: skills a sub-step's start adds with the switch on, where its work needs them and the route didn't attach
them: letitedit-story at the rough cut (it restructures on evidence and updates story_plan.json and the pickups), and
letitedit-fine at both review sub-steps (their fixes retime cuts, joins and holds). Each is attached in full there
(every section applies) and is assessed there.
"""

SKILLS = {
    'letitedit': {
        'body_sha1': 'e9cd1b9ca343a3099b2dc541c8b93b37f25f578b',
        'assessed': ('log_plan', 'rough_cut', 'fine_cut', 'finishing', 'review_rounds', 'final_look'),
        'sections': {
            '## 1. Fix the brief': ('log_plan',),
        },
    },
    'letitedit-craft': {
        'body_sha1': 'bfcccd1605d65df9afecaa73e0469ed5b1630dbd',
        'assessed': ('log_plan', 'rough_cut', 'fine_cut', 'finishing', 'review_rounds', 'final_look'),
        'sections': {
            '## 9. Before a render is shown': ('rough_cut', 'fine_cut', 'finishing', 'review_rounds', 'final_look'),
        },
    },
    'letitedit-modes': {
        'body_sha1': 'f7c1cd1fbbd200a89e0ed3a78adec04761b00b83',
        'assessed': ('log_plan', 'rough_cut', 'fine_cut', 'finishing', 'review_rounds', 'final_look'),
        'sections': {
            '## 1. Pick the mode': ('log_plan', 'review_rounds', 'final_look'),
        },
    },
    'letitedit-firstcut': {
        'body_sha1': 'e2d5505e8f403a9830ec8bef355fc78f58c06983',
        'assessed': ('log_plan', 'rough_cut', 'fine_cut', 'finishing', 'review_rounds', 'final_look'),
        'sections': {
            '## 1. Build it, one stage at a time': ('log_plan', 'rough_cut'),
            '## 1a. Building the cut': ('log_plan', 'rough_cut', 'fine_cut', 'finishing'),
            '## 4. Review it, then show it': ('fine_cut', 'finishing', 'review_rounds', 'final_look'),
            '## 5. Plain-language fixes': ('rough_cut', 'fine_cut', 'finishing', 'review_rounds', 'final_look'),
        },
    },
    'letitedit-log': {
        'body_sha1': '284dfcd9892b2e90278ee9e69f0e23f3c13f07f1',
        'assessed': ('log_plan',),
        'sections': {},
    },
    'letitedit-story': {
        'body_sha1': '3aa2338a2130c04ff7c7ea6eb8c86fd9fee98454',
        'assessed': ('log_plan', 'rough_cut'),
        'sections': {},
    },
    'letitedit-rough': {
        'body_sha1': '066948359e4ac872ab74fa5ffb9aeffc942bc085',
        'assessed': ('rough_cut',),
        'sections': {},
    },
    'letitedit-fine': {
        'body_sha1': '95feb4327a6e435d66c7fa92bbdd6cecd2da1d5f',
        'assessed': ('fine_cut', 'review_rounds', 'final_look'),
        'sections': {},
    },
    'letitedit-finish': {
        'body_sha1': '068f77daba481eed786dc0d7355f366af58b8912',
        'assessed': ('finishing',),
        'sections': {},
    },
    'letitedit-gate': {
        'body_sha1': '52197a0261dc02665a27d717cd50a101c89ac2ec',
        'assessed': ('review_rounds', 'final_look'),
        'sections': {},
    },
    'letitedit-review': {
        'body_sha1': 'a46d630ed0a9c9276820393e8cde8746839eb48f',
        'assessed': ('review_rounds', 'final_look'),
        'sections': {},
    },
    'letitedit-shorts': {
        'body_sha1': '45c12458fc42f8c57fe9d47a56a10e9ddd80d566',
        'assessed': ('log_plan', 'rough_cut', 'fine_cut', 'finishing', 'review_rounds', 'final_look'),
        'sections': {
            '## 11. Export per platform': ('finishing', 'review_rounds', 'final_look'),
        },
    },
    'letitedit-broll': {
        'body_sha1': 'cdf1f0661219ac11c00d9e452567226b5cdbf081',
        'assessed': ('log_plan', 'rough_cut', 'fine_cut', 'finishing', 'review_rounds', 'final_look'),
        'sections': {
            '## 4. Sound under b-roll': ('rough_cut', 'fine_cut', 'finishing', 'review_rounds', 'final_look'),
        },
    },
    'letitedit-graphics': {
        'body_sha1': '691b9d6cbd689ac9bb6e2dbe01ceb035f80e4efa',
        'assessed': ('log_plan', 'rough_cut', 'fine_cut', 'finishing', 'review_rounds', 'final_look'),
        'sections': {
            '## 7. Hand-off': ('finishing', 'review_rounds', 'final_look'),
        },
    },
    'letitedit-layers': {
        'body_sha1': '72c2e5ff7cf5765f6371ead0d6575c61944f2e7d',
        'assessed': ('rough_cut', 'fine_cut', 'finishing', 'review_rounds', 'final_look'),
        'sections': {},
    },
    'letitedit-motion': {
        'body_sha1': 'aa811d504cc6d4a53029997ee5bfc9f812908c31',
        'assessed': ('rough_cut', 'fine_cut', 'finishing', 'review_rounds', 'final_look'),
        'sections': {},
    },
    'letitedit-captions': {
        'body_sha1': 'cfbc8d5fe086c3c2aee858c771ebe3216eb899ac',
        'assessed': ('fine_cut', 'finishing', 'review_rounds', 'final_look'),
        'sections': {},
    },
    'letitedit-sound': {
        'body_sha1': '5ef35c655feafb9039be252a68fcf3acb822c3e1',
        'assessed': ('fine_cut', 'finishing', 'review_rounds', 'final_look'),
        'sections': {
            '## 9. Loudness by deliverable (the one table)': ('finishing', 'review_rounds', 'final_look'),
        },
    },
}

WHY = {
    'letitedit': {
        'Fix the brief': 'brief.json was written in the log-and-plan sub-step; it is attached, and the hand-off '
                         'carries its requirements word for word',
    },
    'letitedit-craft': {
        'Before a render is shown': 'the log-and-plan sub-step makes no edit and no render',
    },
    'letitedit-modes': {
        'Pick the mode': "the mode was chosen in the log-and-plan sub-step (the `modes:` note), and the lead mode's "
                         "playbook comes attached from the brief's mode",
    },
    'letitedit-firstcut': {
        'Build it, one stage at a time': 'the log, story and rough-cut steps are done',
        'Building the cut': 'the cut is built: the review fixes what the review finds, and the rules that hold to the '
                            'export are in their own section',
        'Review it, then show it': 'nothing is reviewed or shown before the fine cut',
        'Plain-language fixes': 'there is no cut yet to fix',
    },
    'letitedit-shorts': {
        'Export per platform': 'the exports per platform come at the finish; earlier sub-steps render previews only',
    },
    'letitedit-broll': {
        'Sound under b-roll': 'the log-and-plan sub-step makes no edit and no mix',
    },
    'letitedit-graphics': {
        'Hand-off': 'the graphics pass runs at the finish',
    },
    'letitedit-sound': {
        'Loudness by deliverable': 'the fine cut runs no score and makes no deliverable export; levels and the master '
                                   'come at the finish',
    },
}

ATTACH = {
    'rough_cut': ('letitedit-story',),
    'review_rounds': ('letitedit-fine',),
    'final_look': ('letitedit-fine',),
}
