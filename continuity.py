"""Explicitly saved, structured conversation bookmarks; no raw chat or inferred traits."""
from booking_store import BookingStore
import memory_store
TTL=90*86400
FOCUSES={'next':'Choose the next action','breakdown':'Break a task into smaller steps','options':'Compare practical approaches','progress':'Review progress','week':'Plan the week','stuck':'Work around a practical obstacle'}

def migrate(c):
    c.execute('''CREATE TABLE IF NOT EXISTS companion_bookmarks(
        user_id INTEGER NOT NULL REFERENCES users(id), goal_id INTEGER NOT NULL REFERENCES companion_goals(id) ON DELETE CASCADE,
        focus TEXT NOT NULL CHECK(focus IN ('next','breakdown','options','progress','week','stuck')),
        updated INTEGER NOT NULL, PRIMARY KEY(user_id,goal_id))''')

def invalidate(c,uid):
    memory_store.rotate(BookingStore(c,'sqlite'),uid)

def save(c,uid,gid,focus,now):
    if focus not in FOCUSES:raise ValueError('Invalid focus.')
    memory_store.save_bookmark(BookingStore(c,'sqlite'),uid,gid,focus,now)

def delete(c,uid,gid=None):
    memory_store.delete_bookmark(BookingStore(c,'sqlite'),uid,gid)

def entries(c,uid,now):
    return BookingStore(c,'sqlite').execute('memory_bookmark_entries',uid,now-TTL).fetchall()

def find(c,uid,now,gid=None):
    return next((r for r in entries(c,uid,now) if gid is None or r['goal_id']==gid),None)

def context(c,uid,goal,now):
    b=find(c,uid,now,goal['id']) if goal else None
    return {'focus':b['focus']} if b else None

def prune(c,now):
    BookingStore(c,'sqlite').execute('memory_bookmark_prune',now-TTL)
