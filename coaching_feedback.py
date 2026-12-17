"""Optional client-reported feedback on the current practical adjustment."""
import hashlib
import json
from datetime import timedelta

RATINGS = ('not_tried', 'helpful', 'not_helpful')
TACTICS = ('unspecified', 'primary_v1', 'alternative_v1')
# The separate goal and check-in foreign keys permit a mismatched owner in imported rows.
# All feedback reads use alias f and this fixed, server-authored predicate.
OWNED_GOAL = 'EXISTS (SELECT 1 FROM companion_goals g WHERE g.id=f.goal_id AND g.user_id=f.user_id)'


# Fixed SQL catalog; the BookingStore selects the reviewed backend placeholders.
SQL = {
    'feedback_integrity': f'SELECT 1 FROM companion_coaching_feedback f WHERE NOT {OWNED_GOAL} LIMIT 1',
    'feedback_save': """INSERT INTO companion_coaching_feedback(user_id,day,goal_id,blocker,rating,token,tactic)
        SELECT ?,?,?,?,?,?,? WHERE EXISTS (SELECT 1 FROM companion_goals WHERE id=? AND user_id=?)
        ON CONFLICT(user_id,day) DO UPDATE SET
        goal_id=excluded.goal_id,blocker=excluded.blocker,rating=excluded.rating,token=excluded.token,tactic=excluded.tactic""",
    'feedback_summary': f'SELECT blocker,rating,COUNT(*) AS n FROM companion_coaching_feedback f WHERE f.user_id=? AND day BETWEEN ? AND ? AND {OWNED_GOAL} GROUP BY blocker,rating ORDER BY blocker,rating',
    'feedback_prior': f'SELECT blocker,rating,COUNT(*) AS n FROM companion_coaching_feedback f WHERE f.user_id=? AND goal_id=? AND day>=? AND day<? AND {OWNED_GOAL} GROUP BY blocker,rating ORDER BY blocker,rating',
    'feedback_tactics': f"SELECT blocker,tactic,rating,COUNT(*) AS n FROM companion_coaching_feedback f WHERE f.user_id=? AND day BETWEEN ? AND ? AND {OWNED_GOAL} AND tactic IN ('primary_v1','alternative_v1') GROUP BY blocker,tactic,rating ORDER BY blocker,tactic,rating",
    'feedback_export': f'SELECT day,goal_id,blocker,rating,tactic FROM companion_coaching_feedback f WHERE f.user_id=? AND {OWNED_GOAL} ORDER BY day',
    'feedback_delete': 'DELETE FROM companion_coaching_feedback WHERE user_id=?',
}


def _sqlite(c):
    # Local SQLite runtime adapter; no environment-based backend selection.
    from booking_store import BookingStore
    return BookingStore(c, 'sqlite')


def assert_integrity_shared(store):
    """Read-only operational check; do not identify, repair or delete suspect rows."""
    if store.one('feedback_integrity'):
        raise ValueError('Feedback goal ownership integrity check failed.')


def assert_integrity(c):
    return assert_integrity_shared(_sqlite(c))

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
    return save_shared(_sqlite(c), uid, day, current, token, rating, tactic)


def save_shared(store, uid, day, current, token, rating, tactic='unspecified'):
    """Caller owns authenticated eligibility, current context and writer transaction."""
    if rating not in RATINGS:
        raise ValueError('Choose a valid feedback response.')
    if (not current or current.get('user_id') != uid or current.get('day') != day.isoformat()
            or not isinstance(token, str) or current['token'] != token):
        raise RuntimeError('Recommendation changed. Reload before submitting feedback.')
    if tactic not in current['offered'] or (rating=='not_tried' and tactic!='unspecified'):
        raise ValueError('Choose an offered approach, or leave the approach unspecified.')
    # Bind goal ownership in the write itself, even if an internal caller supplies
    # a self-consistent but incorrectly scoped recommendation context.
    result = store.execute('feedback_save', uid, day.isoformat(), current['goal_id'],
                           current['blocker'], rating, token, tactic, current['goal_id'], uid)
    if result.rowcount != 1:
        raise RuntimeError('Recommendation changed. Reload before submitting feedback.')


def _rating_counts(rows):
    result = {}
    for row in rows:
        result.setdefault(row['blocker'],dict.fromkeys(RATINGS,0))[row['rating']] = row['n']
    return result


def summary(c, uid, day):
    return summary_shared(_sqlite(c), uid, day)


def summary_shared(store, uid, day):
    start = (day - timedelta(days=13)).isoformat()
    return _rating_counts(store.rows('feedback_summary', uid, start, day.isoformat()))


def prior_for_goal(c, uid, day, rows):
    return prior_for_goal_shared(_sqlite(c), uid, day, rows)


def prior_for_goal_shared(store, uid, day, rows):
    """Prior 14 calendar days, same client and goal; exclude today to stabilize its suggestion."""
    if not rows:
        return {}
    start = (day - timedelta(days=14)).isoformat()
    return _rating_counts(store.rows('feedback_prior', uid, rows[0]['id'], start, day.isoformat()))


def tactic_summary(c, uid, day):
    return tactic_summary_shared(_sqlite(c), uid, day)


def tactic_summary_shared(store, uid, day):
    """Count only explicitly attributed ratings; no imputation or causal ranking."""
    start = (day - timedelta(days=13)).isoformat()
    result = {}
    for row in store.rows('feedback_tactics', uid, start, day.isoformat()):
        result.setdefault(row['blocker'],{}).setdefault(row['tactic'],dict.fromkeys(RATINGS,0))[row['rating']] = row['n']
    return result


def export(c, uid):
    return export_shared(_sqlite(c), uid)


def export_shared(store, uid):
    """Scoped allowlist, no token or invalid legacy goal reference."""
    return store.rows('feedback_export', uid)


def delete_shared(store, uid):
    """Explicit client-authorized deletion, including invalid legacy rows."""
    store.execute('feedback_delete', uid)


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
