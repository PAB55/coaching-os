"""Optional client-reported feedback on the current practical adjustment."""
import hashlib
import json
from datetime import timedelta

RATINGS = ('not_tried', 'helpful', 'not_helpful')
TACTICS = ('unspecified', 'primary_v1', 'alternative_v1')
# The separate goal and check-in foreign keys permit a mismatched owner in imported rows.
# All feedback reads use alias f and this fixed, server-authored predicate.
OWNED_GOAL = 'EXISTS (SELECT 1 FROM companion_goals g WHERE g.id=f.goal_id AND g.user_id=f.user_id)'


def assert_integrity(c):
    """Read-only operational check; do not identify, repair or delete suspect rows."""
    if c.execute(f'SELECT 1 FROM companion_coaching_feedback f WHERE NOT {OWNED_GOAL} LIMIT 1').fetchone():
        raise ValueError('Feedback goal ownership integrity check failed.')


def migrate(c):
    """Add optional attribution without inferring tactics for older ratings."""
    cols = {r[1] for r in c.execute('PRAGMA table_info(companion_coaching_feedback)')}
    if 'tactic' not in cols:
        c.execute("ALTER TABLE companion_coaching_feedback ADD COLUMN tactic TEXT NOT NULL DEFAULT 'unspecified' CHECK(tactic IN ('unspecified','primary_v1','alternative_v1'))")


def context(uid, day, rows, checkin, strategy, adjustment, binding, alternative=False):
    if not rows or checkin is None or min(checkin['available'], rows[0]['block']) <= 0:
        return None
    first = rows[0]
    blocker = checkin['blocker']
    offered = TACTICS if alternative else TACTICS[:2]
    payload = [uid, day.isoformat(), first, dict(checkin), strategy, adjustment, binding, offered]
    token = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return {'goal_id':first['id'], 'blocker':blocker, 'token':token, 'offered':offered,
            'user_id':uid, 'day':day.isoformat()}


def save(c, uid, day, current, token, rating, tactic='unspecified'):
    if rating not in RATINGS:
        raise ValueError('Choose a valid feedback response.')
    if (not current or current.get('user_id') != uid or current.get('day') != day.isoformat()
            or not isinstance(token, str) or current['token'] != token):
        raise RuntimeError('Recommendation changed. Reload before submitting feedback.')
    if tactic not in current['offered'] or (rating=='not_tried' and tactic!='unspecified'):
        raise ValueError('Choose an offered approach, or leave the approach unspecified.')
    # Bind goal ownership in the write itself, even if an internal caller supplies
    # a self-consistent but incorrectly scoped recommendation context.
    result = c.execute('''INSERT INTO companion_coaching_feedback(user_id,day,goal_id,blocker,rating,token,tactic)
        SELECT ?,?,?,?,?,?,? WHERE EXISTS (SELECT 1 FROM companion_goals WHERE id=? AND user_id=?)
        ON CONFLICT(user_id,day) DO UPDATE SET
        goal_id=excluded.goal_id,blocker=excluded.blocker,rating=excluded.rating,token=excluded.token,tactic=excluded.tactic''',
        (uid,day.isoformat(),current['goal_id'],current['blocker'],rating,token,tactic,current['goal_id'],uid))
    if result.rowcount != 1:
        raise RuntimeError('Recommendation changed. Reload before submitting feedback.')


def summary(c, uid, day):
    start = (day - timedelta(days=13)).isoformat()
    rows = c.execute(f'SELECT blocker,rating,COUNT(*) FROM companion_coaching_feedback f WHERE f.user_id=? AND day BETWEEN ? AND ? AND {OWNED_GOAL} GROUP BY blocker,rating ORDER BY blocker,rating', (uid,start,day.isoformat())).fetchall()
    result = {}
    for blocker,rating,count in rows:
        result.setdefault(blocker,dict.fromkeys(RATINGS,0))[rating] = count
    return result


def prior_for_goal(c, uid, day, rows):
    """Prior 14 calendar days, same client and goal; exclude today to stabilize its suggestion."""
    if not rows:
        return {}
    start = (day - timedelta(days=14)).isoformat()
    ratings = c.execute(f'SELECT blocker,rating,COUNT(*) FROM companion_coaching_feedback f WHERE f.user_id=? AND goal_id=? AND day>=? AND day<? AND {OWNED_GOAL} GROUP BY blocker,rating ORDER BY blocker,rating', (uid,rows[0]['id'],start,day.isoformat())).fetchall()
    result = {}
    for blocker,rating,count in ratings:
        result.setdefault(blocker,dict.fromkeys(RATINGS,0))[rating] = count
    return result


def tactic_summary(c, uid, day):
    """Count only explicitly attributed ratings; no imputation or causal ranking."""
    start = (day - timedelta(days=13)).isoformat()
    rows = c.execute(f"SELECT blocker,tactic,rating,COUNT(*) FROM companion_coaching_feedback f WHERE f.user_id=? AND day BETWEEN ? AND ? AND {OWNED_GOAL} AND tactic IN ('primary_v1','alternative_v1') GROUP BY blocker,tactic,rating ORDER BY blocker,tactic,rating", (uid,start,day.isoformat())).fetchall()
    result = {}
    for blocker,tactic,rating,count in rows:
        result.setdefault(blocker,{}).setdefault(tactic,dict.fromkeys(RATINGS,0))[rating] = count
    return result


def tactic_reply(data):
    if not data:
        return 'No approach-specific ratings recorded in the last 14 days.'
    labels = {'primary_v1':'First approach', 'alternative_v1':'Alternative approach'}
    parts = []
    for blocker, tactics in sorted(data.items()):
        for tactic, ratings in sorted(tactics.items()):
            parts.append(f"{blocker.capitalize()} — {labels[tactic]}: {ratings['helpful']} helpful, {ratings['not_helpful']} not helpful.")
    return ' '.join(parts) + ' Only explicitly attributed ratings are included; these do not establish comparative effectiveness.'


def reply(data):
    if not data:
        return 'No optional coaching feedback recorded in the last 14 days.'
    parts = []
    for blocker, ratings in sorted(data.items()):
        parts.append(f"{blocker.capitalize()}: {ratings['helpful']} helpful, {ratings['not_helpful']} not helpful, {ratings['not_tried']} not tried.")
    return ' '.join(parts) + ' These are voluntary ratings, not a causal effectiveness estimate.'
