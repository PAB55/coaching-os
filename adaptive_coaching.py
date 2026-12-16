"""Read-only practical coaching from explicit check-ins and owned goal options."""
from progress_insights import ADJUSTMENTS

ACTIONS = {
    'time': 'Choose one small part of the milestone; leave the rest for later.',
    'clarity': 'Write one sentence describing what would count as finished.',
    'resources': 'List one missing resource and where you could obtain it.',
    'schedule': 'Identify a workable time and leave a buffer around it.',
    'none': 'Choose one concrete part of the milestone to work on.',
}


def recommend(rows, checkin, history, prefs=None):
    """Return a bounded suggestion, never a changed goal or inferred personality."""
    prefs = prefs or {}
    if not rows:
        return 'No unfinished milestones to coach on. Review completed work or choose a new practical goal.'
    first = rows[0]
    prefix = f"Next milestone: {first['title']} — {first['task']} (due {first['due']})."
    if first['overdue']:
        prefix += ' This milestone is overdue.'
    if checkin is None:
        result = prefix + ' No check-in today; available time is unknown. Choose a work block before assigning time.'
        recurring = history['recurring']
        if recurring:
            obstacle = recurring[0]
            result += f" You selected {obstacle['blocker']} on {obstacle['days']} recent check-in days. For a future block: {ADJUSTMENTS[obstacle['blocker']]}"
        return result
    budget = min(checkin['available'], first['block'])
    if budget <= 0:
        return prefix + ' Your check-in shows no available time today. No work is assigned; choose a later block.'
    # A current explicit obstacle (including none) takes precedence over history.
    blocker = checkin['blocker']
    action = ACTIONS.get(blocker, ACTIONS['none'])
    lead = {'warm':'We can keep this manageable. ', 'neutral':'Here is a practical option. '}.get(prefs.get('tone'), '')
    result = lead + prefix + f' Suggested work block: {budget} minutes.'
    if budget < first['estimate']:
        result += ' This is a partial start, not a completion estimate.'
    if blocker in ADJUSTMENTS:
        result += f' Your current check-in identifies {blocker} as the obstacle.'
    if prefs.get('format') == 'checklist':
        result += ' Checklist: 1) ' + action + ' 2) Stop at the end of the available block.'
    else:
        result += ' ' + action
    if prefs.get('accountability') == 'structured':
        result += ' Record the result before choosing another action.'
    elif prefs.get('accountability') == 'autonomy':
        result += ' Choose whether this approach fits your priorities.'
    elif prefs.get('accountability') == 'gentle':
        result += ' You can leave unfinished work for another day.'
    if prefs.get('detail') == 'expanded':
        result += ' Keep the recorded milestone and deadline unchanged unless you choose to revise them.'
    return result
