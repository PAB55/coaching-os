"""Read-only observations from explicit check-ins, not inferred traits."""
from collections import Counter
from datetime import timedelta

ADJUSTMENTS = {
    'time': 'Try a smaller work block and leave unfinished work for later.',
    'clarity': 'Write a concrete completion criterion before choosing a work block.',
    'resources': 'Identify one missing resource and a way to obtain it.',
    'schedule': 'Choose a different available time and leave a buffer.',
}


def review(c, uid, day):
    from booking_store import BookingStore
    return review_shared(BookingStore(c, 'sqlite'), uid, day)


def review_shared(store, uid, day):
    """Compare two nonoverlapping seven-day periods; absent days stay unknown."""
    start = (day - timedelta(days=13)).isoformat()
    split = (day - timedelta(days=6)).isoformat()
    end = day.isoformat()
    rows = store.rows('checkin_insights', uid, start, end)
    recent = [r for r in rows if r['day'] >= split]
    prior = [r for r in rows if r['day'] < split]
    def stats(items):
        return {'days':len(items),'minutes':sum(r['worked'] for r in items)}
    counts = Counter(r['blocker'] for r in recent if r['blocker'] in ADJUSTMENTS)
    recurring = [{'blocker':k,'days':n,'adjustment':ADJUSTMENTS[k]} for k,n in sorted(counts.items(),key=lambda x:(-x[1],x[0])) if n>=2]
    current, previous = stats(recent), stats(prior)
    return {'recent':current,'prior':previous,'recurring':recurring,'comparable':current['days']==previous['days']==7}


def reply(data):
    current, prior = data['recent'],data['prior']
    if not current['days']:
        return 'No check-ins recorded in the last seven days. Missing days are unknown, not zero work. You can record a check-in when useful.'
    answer = f"Last seven days: {current['days']} of 7 check-in days, {current['minutes']} self-reported minutes worked. Previous seven days: {prior['days']} of 7 check-in days, {prior['minutes']} recorded minutes."
    if data['comparable']:
        delta=current['minutes']-prior['minutes']
        answer += f" Recorded work changed by {delta:+d} minutes; this does not measure work quality or goal completion."
    else:
        answer += ' Coverage is incomplete, so no week-to-week change is inferred; missing days are unknown.'
    for row in data['recurring']:
        answer += f" You selected {row['blocker']} on {row['days']} recent check-in days. For a future available work block: {row['adjustment']}"
    return answer
