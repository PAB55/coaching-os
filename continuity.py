"""Explicitly saved, structured conversation bookmarks; no raw chat or inferred traits."""
import secrets
import planner
TTL=90*86400
FOCUSES={'next':'Choose the next action','breakdown':'Break a task into smaller steps','options':'Compare practical approaches','progress':'Review progress','week':'Plan the week','stuck':'Work around a practical obstacle'}

def migrate(c):
    c.execute('''CREATE TABLE IF NOT EXISTS companion_bookmarks(
        user_id INTEGER NOT NULL REFERENCES users(id), goal_id INTEGER NOT NULL REFERENCES companion_goals(id) ON DELETE CASCADE,
        focus TEXT NOT NULL CHECK(focus IN ('next','breakdown','options','progress','week','stuck')),
        updated INTEGER NOT NULL, PRIMARY KEY(user_id,goal_id))''')

def invalidate(c,uid):
    c.execute('UPDATE companion_memory SET nonce=? WHERE user_id=?',(secrets.token_hex(16),uid))

def save(c,uid,gid,focus,now):
    if focus not in FOCUSES:raise ValueError('Invalid focus.')
    if not planner.lookup(c,uid,gid):raise LookupError('Goal not found.')
    c.execute('INSERT INTO companion_bookmarks VALUES(?,?,?,?) ON CONFLICT(user_id,goal_id) DO UPDATE SET focus=excluded.focus,updated=excluded.updated',(uid,gid,focus,now))
    invalidate(c,uid)

def delete(c,uid,gid=None):
    if gid is None:c.execute('DELETE FROM companion_bookmarks WHERE user_id=?',(uid,))
    else:c.execute('DELETE FROM companion_bookmarks WHERE user_id=? AND goal_id=?',(uid,gid))
    invalidate(c,uid)

def entries(c,uid,now):
    return c.execute('''SELECT b.goal_id,b.focus,b.updated FROM companion_bookmarks b JOIN companion_goals g ON g.id=b.goal_id AND g.user_id=b.user_id WHERE b.user_id=? AND b.updated>=? ORDER BY b.updated DESC,b.goal_id DESC''',(uid,now-TTL)).fetchall()

def find(c,uid,now,gid=None):
    return next((r for r in entries(c,uid,now) if gid is None or r['goal_id']==gid),None)

def context(c,uid,goal,now):
    b=find(c,uid,now,goal['id']) if goal else None
    return {'focus':b['focus']} if b else None

def prune(c,now):
    c.execute('DELETE FROM companion_bookmarks WHERE updated<?',(now-TTL,))
