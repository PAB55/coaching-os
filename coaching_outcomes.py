"""Observed follow-through after self-reported practical obstacles, not causal effects."""
from datetime import timedelta

from progress_insights import ADJUSTMENTS


def review(c, uid, day):
    from booking_store import BookingStore
    return review_shared(BookingStore(c, 'sqlite'), uid, day)


def review_shared(store, uid, day):
    """Use adjacent recorded calendar days only; never impute missing outcomes."""
    start = day - timedelta(days=13)
    rows = store.rows('checkin_outcomes', uid, start.isoformat(), day.isoformat())
    by_day = {r['day']: r for r in rows}
    result = {k: {'observations': 0, 'followup': 0, 'worked': 0, 'finished': 0}
              for k in ADJUSTMENTS}
    for offset in range(13):
        current = start + timedelta(days=offset)
        first = by_day.get(current.isoformat())
        if not first or first['blocker'] not in result:
            continue
        counts = result[first['blocker']]
        counts['observations'] += 1
        later = by_day.get((current + timedelta(days=1)).isoformat())
        if later is None:
            continue
        counts['followup'] += 1
        # Positive minutes and a finished-task status are separate observations.
        counts['worked'] += int(later['worked'] > 0)
        counts['finished'] += int(later['status'] == 'finished')
    return [{'blocker': k, **v, 'missing': v['observations'] - v['followup']}
            for k, v in sorted(result.items()) if v['observations']]


def reply(rows):
    if not rows:
        return 'No practical obstacles recorded with a possible next-day follow-up in the last 14 days. No coaching effect can be estimated.'
    parts = []
    for r in rows:
        parts.append(f"{r['blocker'].capitalize()}: {r['observations']} obstacle days, "
                     f"{r['followup']} next-day check-ins, {r['missing']} missing. "
                     f"Of the recorded follow-ups, {r['worked']} reported positive work minutes "
                     f"and {r['finished']} reported finishing a task.")
    return ' '.join(parts) + ' These are self-reported observations, not evidence that a coaching suggestion caused an outcome. Missing days are unknown; today has no next-day outcome yet.'
