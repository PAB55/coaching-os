"""Backend-neutral development reads and synthetic reminder queue."""
import companion_access

SQL = {
    'development_checkin_today': 'SELECT available,blocker FROM companion_checkins WHERE user_id=? AND day=?',
    'development_checkins': 'SELECT * FROM companion_checkins WHERE user_id=? AND day BETWEEN ? AND ? ORDER BY day DESC',
    'development_completions': 'SELECT COUNT(*) AS n FROM companion_step_events e JOIN companion_goals g ON g.id=e.goal_id AND g.user_id=e.user_id JOIN companion_steps s ON s.goal_id=e.goal_id AND s.ordinal=e.ordinal WHERE e.user_id=? AND e.day BETWEEN ? AND ? AND e.done=1 AND s.done=1 AND e.id=(SELECT MAX(x.id) FROM companion_step_events x WHERE x.goal_id=e.goal_id AND x.ordinal=e.ordinal AND x.user_id=e.user_id)',
    'reminder_user': 'SELECT id FROM users WHERE email=?',
    'reminder_suppression': 'SELECT 1 FROM suppression WHERE email=?',
    'reminder_pref': 'SELECT * FROM companion_reminder_prefs WHERE user_id=?',
    'reminder_candidates': 'SELECT p.*,u.email FROM companion_reminder_prefs p JOIN users u ON u.id=p.user_id ORDER BY p.user_id',
    'reminder_duplicate': "SELECT 1 FROM outbox WHERE event_key=? OR (event_key IN (?,?) AND status IN ('queued','simulated'))",
}


def due(pref, local):
    return pref['hour']<=local.hour<=20 and (pref['cadence']=='daily' or (pref['cadence']=='weekly' and local.weekday()==pref['weekday']))


def reminder_allowed(store, row, now, tz, stripe_mode, stripe_key_valid):
    """Recheck eligibility, opt-in, delivery time and same-day check-in."""
    if row['kind']!='companion_reminder':
        return True
    user=store.one('reminder_user',row['recipient'])
    if not user or store.one('reminder_suppression',row['recipient']):
        return False
    uid=user['id']
    if not companion_access.eligible_profile(store,uid,int(now.timestamp()),stripe_mode,stripe_key_valid):
        return False
    pref=store.one('reminder_pref',uid)
    local=now.astimezone(tz)
    key=f'companion:{uid}:{pref["cadence"]}:{local.date().isoformat()}' if pref else ''
    if not pref or key!=row['event_key'] or not due(pref,local):
        return False
    return not bool(store.one('development_checkin_today',uid,local.date().isoformat()))


def queue(store, now, tz, stripe_mode, stripe_key_valid):
    """Queue synthetic messages only, under the caller-owned writer transaction."""
    local=now.astimezone(tz); day=local.date().isoformat()
    count=0
    for pref in store.rows('reminder_candidates'):
        if not due(pref,local):
            continue
        uid=pref['user_id']
        key=f'companion:{uid}:{pref["cadence"]}:{day}'
        row={'kind':'companion_reminder','recipient':pref['email'],'event_key':key}
        if not reminder_allowed(store,row,now,tz,stripe_mode,stripe_key_valid):
            continue
        if store.one('reminder_duplicate',key,f'companion:{uid}:daily:{day}',f'companion:{uid}:weekly:{day}'):
            continue
        count+=store.execute('outbox',pref['email'],'companion_reminder',
                             'Synthetic reminder: visit your private planning workspace to review your next steps.',key,0).rowcount
    return count
