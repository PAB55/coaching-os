"""Optional client-reported feedback on the current practical adjustment."""
import hashlib
import json
from datetime import timedelta

RATINGS = ('not_tried', 'helpful', 'not_helpful')


def context(uid, day, rows, checkin, strategy, adjustment, binding):
    if not rows or checkin is None or min(checkin['available'], rows[0]['block']) <= 0:
        return None
    first = rows[0]
    blocker = checkin['blocker']
    payload = [uid, day.isoformat(), first, dict(checkin), strategy, adjustment, binding]
    token = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return {'goal_id':first['id'], 'blocker':blocker, 'token':token}


def save(c, uid, day, current, token, rating):
    if rating not in RATINGS:
        raise ValueError('Choose a valid feedback response.')
    if not current or not isinstance(token, str) or current['token'] != token:
        raise RuntimeError('Recommendation changed. Reload before submitting feedback.')
    c.execute('''INSERT INTO companion_coaching_feedback(user_id,day,goal_id,blocker,rating,token)
        VALUES(?,?,?,?,?,?) ON CONFLICT(user_id,day) DO UPDATE SET
        goal_id=excluded.goal_id,blocker=excluded.blocker,rating=excluded.rating,token=excluded.token''',
        (uid,day.isoformat(),current['goal_id'],current['blocker'],rating,token))


def summary(c, uid, day):
    start = (day - timedelta(days=13)).isoformat()
    rows = c.execute('SELECT blocker,rating,COUNT(*) FROM companion_coaching_feedback WHERE user_id=? AND day BETWEEN ? AND ? GROUP BY blocker,rating ORDER BY blocker,rating', (uid,start,day.isoformat())).fetchall()
    result = {}
    for blocker,rating,count in rows:
        result.setdefault(blocker,dict.fromkeys(RATINGS,0))[rating] = count
    return result


def prior_for_goal(c, uid, day, rows):
    """Prior 14 calendar days, same client and goal; exclude today to stabilize its suggestion."""
    if not rows:
        return {}
    start = (day - timedelta(days=14)).isoformat()
    ratings = c.execute('SELECT blocker,rating,COUNT(*) FROM companion_coaching_feedback WHERE user_id=? AND goal_id=? AND day>=? AND day<? GROUP BY blocker,rating ORDER BY blocker,rating', (uid,rows[0]['id'],start,day.isoformat())).fetchall()
    result = {}
    for blocker,rating,count in ratings:
        result.setdefault(blocker,dict.fromkeys(RATINGS,0))[rating] = count
    return result


def reply(data):
    if not data:
        return 'No optional coaching feedback recorded in the last 14 days.'
    parts = []
    for blocker, ratings in sorted(data.items()):
        parts.append(f"{blocker.capitalize()}: {ratings['helpful']} helpful, {ratings['not_helpful']} not helpful, {ratings['not_tried']} not tried.")
    return ' '.join(parts) + ' These are voluntary ratings, not a causal effectiveness estimate.'
