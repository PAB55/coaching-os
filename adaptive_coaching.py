"""Read-only practical coaching from explicit check-ins and owned goal options."""
from progress_insights import ADJUSTMENTS

ACTIONS = {
    'time': 'Choose one small part of the milestone; leave the rest for later.',
    'clarity': 'Write one sentence describing what would count as finished.',
    'resources': 'List one missing resource and where you could obtain it.',
    'schedule': 'Identify a workable time and leave a buffer around it.',
    'none': 'Choose one concrete part of the milestone to work on.',
}


ALTERNATIVES = {
    'time': 'Try identifying the first action that fits this block instead of dividing the entire milestone.',
    'clarity': 'Try listing one example of an acceptable result instead of writing a completion criterion.',
    'resources': 'Try identifying a part you can complete with resources already available.',
    'schedule': 'Try choosing a smaller task that fits an existing opening in your schedule.',
    'none': 'Try choosing between two concrete starting actions before working on one.',
}


def select_goal(rows, goal_id=None):
    """An explicitly selected owned goal never falls back to another goal."""
    return rows if goal_id is None else [row for row in rows if row['id']==goal_id]


def alternative_offered(blocker, feedback=None):
    ratings = (feedback or {}).get(blocker, {})
    negative = ratings.get('not_helpful', 0)
    return blocker in ALTERNATIVES and negative >= 2 and negative > ratings.get('helpful', 0)


def recommend(rows, checkin, history, prefs=None, feedback=None):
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
    # Aggregate ratings do not identify which particular tactic worked. Offer a
    # choice, never a causal ranking or an additional assignment.
    ratings = (feedback or {}).get(blocker, {})
    negative = ratings.get('not_helpful', 0)
    positive = ratings.get('helpful', 0)
    if alternative_offered(blocker, feedback):
        result += (f' On earlier days for this goal and obstacle, you rated {negative} suggestions not helpful and {positive} helpful.'
                   ' You can choose a different approach; these ratings do not establish which tactic works.')
        action += ' Or: ' + ALTERNATIVES[blocker] + ' Choose only one approach within the same block.'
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
