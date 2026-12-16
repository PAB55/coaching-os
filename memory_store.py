"""Shared structured conversation state; caller owns eligibility and writer transaction."""
import secrets

SQL = {
    'memory_read': 'SELECT * FROM companion_memory WHERE user_id=?',
    'memory_set': 'INSERT INTO companion_memory(user_id,enabled,nonce) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET enabled=excluded.enabled,nonce=excluded.nonce,goal_id=NULL,intent=NULL,updated=NULL',
    'memory_rotate': 'UPDATE companion_memory SET nonce=? WHERE user_id=?',
    'memory_remember': 'UPDATE companion_memory SET goal_id=?,intent=?,updated=? WHERE user_id=? AND enabled=1 AND EXISTS (SELECT 1 FROM companion_goals WHERE id=? AND user_id=?)',
    'memory_prune': 'UPDATE companion_memory SET goal_id=NULL,intent=NULL,updated=NULL WHERE updated<?',
    'memory_global_usage': 'SELECT COALESCE(SUM(count),0) AS n FROM companion_provider_usage WHERE day=?',
    'memory_user_usage': 'SELECT count FROM companion_provider_usage WHERE day=? AND user_id=?',
    'memory_charge': 'INSERT INTO companion_provider_usage(user_id,day,count) VALUES(?,?,1) ON CONFLICT(user_id,day) DO UPDATE SET count=companion_provider_usage.count+1',
    'memory_ticket': 'INSERT INTO companion_memory(user_id,enabled,nonce) VALUES(?,0,?) ON CONFLICT(user_id) DO UPDATE SET nonce=excluded.nonce',
    'memory_preferences_read': 'SELECT tone,detail,format,accountability FROM companion_preferences WHERE user_id=?',
    'memory_preferences_save': 'INSERT INTO companion_preferences(user_id,tone,detail,format,accountability) VALUES(?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET tone=excluded.tone,detail=excluded.detail,format=excluded.format,accountability=excluded.accountability',
    'memory_bookmark_save': 'INSERT INTO companion_bookmarks(user_id,goal_id,focus,updated) VALUES(?,?,?,?) ON CONFLICT(user_id,goal_id) DO UPDATE SET focus=excluded.focus,updated=excluded.updated',
    'memory_bookmark_delete': 'DELETE FROM companion_bookmarks WHERE user_id=? AND goal_id=?',
    'memory_bookmark_entries': 'SELECT b.goal_id,b.focus,b.updated FROM companion_bookmarks b JOIN companion_goals g ON g.id=b.goal_id AND g.user_id=b.user_id WHERE b.user_id=? AND b.updated>=? ORDER BY b.updated DESC,b.goal_id DESC',
    'memory_bookmark_prune': 'DELETE FROM companion_bookmarks WHERE updated<?',
}


def rotate(store, uid):
    store.execute('memory_rotate', secrets.token_hex(16), uid)


def set_memory(store, uid, enabled):
    store.execute('memory_set', uid, int(enabled), secrets.token_hex(16))


def remember(store, uid, gid, intent, now):
    return store.execute('memory_remember', gid, intent, now, uid, gid, uid).rowcount == 1


def forget(store, uid):
    store.execute('privacy_bookmarks', uid)
    store.execute('privacy_memory', uid)


def reserve(store, uid, day, global_limit, user_limit):
    """All competing reservations must acquire the same writer lock first."""
    if (type(global_limit) is not int or type(user_limit) is not int
            or global_limit <= 0 or user_limit <= 0):
        return None
    count = store.one('memory_global_usage', day)['n']
    row = store.one('memory_user_usage', day, uid)
    if count >= global_limit or (row and row['count'] >= user_limit):
        return None
    nonce = secrets.token_hex(16)
    store.execute('memory_charge', uid, day)
    store.execute('memory_ticket', uid, nonce)
    return nonce


def save_preferences(store, uid, values):
    store.execute('memory_preferences_save', uid, *values)
    rotate(store, uid)


def clear_preferences(store, uid):
    store.execute('privacy_preferences', uid)
    rotate(store, uid)


def save_bookmark(store, uid, gid, focus, now):
    if not store.one('progress_owned_goal', uid, gid):
        raise LookupError('Goal not found.')
    store.execute('memory_bookmark_save', uid, gid, focus, now)
    rotate(store, uid)


def delete_bookmark(store, uid, gid=None):
    if gid is None:
        store.execute('privacy_bookmarks', uid)
    else:
        store.execute('memory_bookmark_delete', uid, gid)
    rotate(store, uid)
