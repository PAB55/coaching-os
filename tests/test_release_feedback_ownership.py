"""Synthetic regression for the feedback write ownership boundary."""
from datetime import date
import sqlite3
import pytest
import coaching_feedback as cf

DAY = date(2026, 12, 16)

@pytest.fixture
def db():
    c = sqlite3.connect(':memory:')
    c.execute('PRAGMA foreign_keys=ON')
    c.executescript('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL, password TEXT NOT NULL, role TEXT CHECK(role IN ('owner','client')) NOT NULL, region TEXT DEFAULT 'NY', marketing INTEGER DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS companion_goals(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),domain TEXT NOT NULL,days INTEGER NOT NULL,minutes INTEGER NOT NULL,created TEXT NOT NULL,due TEXT NOT NULL,blocker TEXT NOT NULL DEFAULT 'none');
CREATE TABLE IF NOT EXISTS companion_checkins(user_id INTEGER REFERENCES users(id),day TEXT NOT NULL,available INTEGER NOT NULL CHECK(available BETWEEN 0 AND 120),worked INTEGER NOT NULL CHECK(worked BETWEEN 0 AND 240),status TEXT NOT NULL,blocker TEXT NOT NULL,PRIMARY KEY(user_id,day));
CREATE TABLE IF NOT EXISTS companion_coaching_feedback(user_id INTEGER NOT NULL,day TEXT NOT NULL,goal_id INTEGER NOT NULL REFERENCES companion_goals(id) ON DELETE CASCADE,blocker TEXT NOT NULL CHECK(blocker IN ('time','clarity','resources','schedule','none')),rating TEXT NOT NULL CHECK(rating IN ('not_tried','helpful','not_helpful')),token TEXT NOT NULL, tactic TEXT NOT NULL DEFAULT 'unspecified' CHECK(tactic IN ('unspecified','primary_v1','alternative_v1')),PRIMARY KEY(user_id,day),FOREIGN KEY(user_id,day) REFERENCES companion_checkins(user_id,day) ON DELETE CASCADE);''')
    for uid in (1,2):
        c.execute('INSERT INTO users(id,email,name,password,role) VALUES(?,?,?,?,?)',(uid,f'{uid}@example.test','Fixture','synthetic','client'))
        c.execute('INSERT INTO companion_goals(id,user_id,domain,days,minutes,created,due) VALUES(?,?,?,?,?,?,?)',(uid*10,uid,'career',30,15,DAY.isoformat(),'2026-12-31'))
        c.execute('INSERT INTO companion_checkins VALUES(?,?,?,?,?,?)',(uid,DAY.isoformat(),15,0,'planned','time'))
    c.commit()
    yield c
    c.close()


def record(c, uid, goal, rating='helpful'):
    ctx=cf.context(uid,DAY,[{'id':goal,'block':15}],{'available':15,'blocker':'time'},'deadline','Synthetic',[1,1])
    cf.save(c,uid,DAY,ctx,ctx['token'],rating)


def rows(c):
    return c.execute('SELECT user_id,goal_id,rating FROM companion_coaching_feedback ORDER BY user_id').fetchall()


def test_reject_consistent_context_for_foreign_goal(db):
    with pytest.raises(RuntimeError,match='Recommendation changed'):
        record(db,1,20)
    assert rows(db)==[]


def test_reject_foreign_goal_without_overwriting_valid_feedback(db):
    record(db,1,10);record(db,2,20)
    with pytest.raises(RuntimeError,match='Recommendation changed'):
        record(db,1,20,'not_helpful')
    assert rows(db)==[(1,10,'helpful'),(2,20,'helpful')]


def test_reject_deleted_goal_as_stale_context(db):
    db.execute('DELETE FROM companion_goals WHERE id=10')
    with pytest.raises(RuntimeError,match='Recommendation changed'):
        record(db,1,10)
    assert rows(db)==[]


def test_same_owner_insert_and_update(db):
    record(db,1,10);record(db,2,20);record(db,1,10,'not_helpful')
    assert rows(db)==[(1,10,'not_helpful'),(2,20,'helpful')]
