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
    if budget <= 0:
        return prefix + ' No available work time today. Choose your next available work block.'
    tone = prefs.get('tone')
    lead = {'warm': 'We can keep this manageable. ', 'neutral': 'Here is the current plan. '}.get(tone, '')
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
