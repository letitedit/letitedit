"""The limits of Google's agy (1.5.20) that letitedit stays under. Antigravity only.

agy declares a session's tools smallest first up to about 40,000 bytes of declarations and drops the rest, keeps 192,000
bytes of a message (its own opening tag included) and 10,240 bytes of a tool's reply (letitedit.app.antigravity_reading).
The tool sets themselves are in letitedit.server.tool_profiles.ANTIGRAVITY.
"""

DECLARATION_LIMIT = 36_000      # the most bytes of tool declarations in a session (letitedit.server.antigravity_tools)
TOOL_LIMIT = 45                 # and the most tools, the two stage file tools included (50 have been seen declared)
PROMPT_LIMIT = 180_000          # a message has fewer UTF-8 bytes than this

# Several names run the same work (the stages of a visible New video, the phases and the Studio sub-steps).
PROFILES = {
    'log': 'log', 'story': 'log', 'log_plan': 'log',
    'plan_rough': 'plan',
    'rough': 'rough', 'rough_cut': 'rough',
    'fine': 'fine', 'fine_cut': 'fine',
    'finish': 'finish', 'finishing': 'finish', 'fine_finish': 'finish',
    'review': 'review', 'review_rounds': 'review', 'final_look': 'review', 'review_export': 'review',
    'chat': 'chat',
}


def profile(stage):
    return 'antigravity-' + PROFILES[stage]


def environment(stage, extras=()):
    """The tool server's environment for a stage. The limits hold whatever the optional switches say."""
    return {'LETITEDIT_TOOL_PROFILE': profile(stage), 'LETITEDIT_TOOL_PROFILES': '1',
            'LETITEDIT_TOOL_PROFILE_EXTRA': ','.join(extras), 'LETITEDIT_SKILL_SECTIONS': '1'}


class PromptTooLarge(ValueError):
    pass


def check_text(*blocks):
    size = sum(len(str(text).encode('utf-8')) for text in blocks)
    if size >= PROMPT_LIMIT:
        raise PromptTooLarge(f'Antigravity takes messages under {PROMPT_LIMIT:,} bytes and cuts longer ones. This one is '
                             f'{size:,} bytes, so nothing was sent. Make it shorter, or use Claude or Codex for it.')
