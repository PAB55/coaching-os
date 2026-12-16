"""Personalized, deterministic planning replies using explicit client choices only."""


def next_reply(goal, mode, available, blocker, prefs, example=None, today=None):
    """Return None for the legacy/default path; never change the recorded plan."""
    if mode not in ('next', 'stuck') or not goal or not any(
        prefs.get(k, 'default') != 'default' for k in ('tone', 'detail', 'format', 'accountability')
    ):
        return None
    step = next((s for s in goal['steps'] if not s['done']), None)
    if not step:
        return None
    budget = min(goal['minutes'], step['minutes'], available if available is not None else goal['minutes'])
    prefix = f"{goal['title']}: {goal['completed']} of {goal['total']} milestones complete."
    tone = prefs.get('tone')
    lead = {'warm': 'We can keep this manageable. ', 'neutral': 'Here is the current plan. '}.get(tone, '')
    if budget <= 0:
        body = f"Next: {step['title']} (due {step['due']}). No available work time today. Choose your next available work block."
        if today is not None and step['due'] < today:
            body += ' This milestone is overdue; review available time before rescheduling.'
        return lead + prefix + ' ' + body
    body = f"Next: {step['title']} (due {step['due']}). Reserve {budget} minutes for this block."
    if today is not None and step['due'] < today:
        body += ' This milestone is overdue; review available time and avoid trying to catch up in one sitting.'
    if (mode == 'stuck' or available is not None) and blocker:
        body += ' ' + blocker
    fmt = prefs.get('format')
    if fmt in ('example', 'checklist', 'discussion') and example:
        body += ' ' + example
    if prefs.get('detail') != 'brief' and budget < step['minutes']:
        body += f" The full milestone is estimated at {step['minutes']} minutes; this block is only a start."
    if prefs.get('detail') == 'expanded':
        body += ' Review the completion criterion before recording progress.'
    accountability = prefs.get('accountability')
    if accountability == 'structured':
        body += ' Record what is complete and choose one next action.'
    elif accountability == 'autonomy':
        body += ' You can choose a different work block if that fits better.'
    elif accountability == 'gentle':
        body += ' Unfinished work can wait for another available block.'
    return lead + prefix + ' ' + body


def contextual_answer(goal, mode, today, checkin, prefs=None, example_factory=None):
    """Use one local planning policy for direct chat and saved-focus resumption."""
    import planner
    fallback = planner.checked_reply(goal, mode, today, checkin)
    if not goal or mode not in ('next', 'stuck') or not prefs:
        return fallback
    step = next((s for s in goal['steps'] if not s['done']), None)
    if not step:
        return fallback
    available = checkin['available'] if checkin is not None else None
    blocker = planner.BLOCKERS[checkin['blocker'] if checkin is not None else goal['blocker']]
    example = None
    if (example_factory and prefs.get('format') in ('example', 'checklist', 'discussion')
            and min(goal['minutes'], step['minutes'], available if available is not None else goal['minutes']) > 0):
        example = example_factory(goal, 'first_action', available,
                                  dict(prefs, tone='default', detail='default', accountability='default'))
    personalized = next_reply(goal, mode, available, blocker, prefs, example, today=today.isoformat())
    return personalized if personalized is not None else fallback
