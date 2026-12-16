"""Synthetic feedback boundary checks for PR #16. No app or provider dependencies."""
from datetime import date, timedelta
import sqlite3
import pytest
import coaching_feedback as cf

DAY = date(2026, 12, 16)

@pytest.fixture
def db():
    c = sqlite3.connect(':memory:')
    c.execute('PRAGMA foreign_keys=ON')
    c.executescript('''CREATE TABLE users(id INTEGER PRIMARY KEY);
    INSERT INTO users VALUES(1),(2);
    CREATE TABLE companion_goals(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id));
    INSERT INTO companion_goals VALUES(10,1),(11,1),(20,2);
    CREATE TABLE companion_checkins(user_id INTEGER REFERENCES users(id),day TEXT NOT NULL,available INTEGER NOT NULL CHECK(available BETWEEN 0 AND 120),worked INTEGER NOT NULL CHECK(worked BETWEEN 0 AND 240),status TEXT NOT NULL,blocker TEXT NOT NULL,PRIMARY KEY(user_id,day));
    CREATE TABLE IF NOT EXISTS companion_coaching_feedback(user_id INTEGER NOT NULL,day TEXT NOT NULL,goal_id INTEGER NOT NULL REFERENCES companion_goals(id) ON DELETE CASCADE,blocker TEXT NOT NULL CHECK(blocker IN ('time','clarity','resources','schedule','none')),rating TEXT NOT NULL CHECK(rating IN ('not_tried','helpful','not_helpful')),token TEXT NOT NULL, tactic TEXT NOT NULL DEFAULT 'unspecified' CHECK(tactic IN ('unspecified','primary_v1','alternative_v1')),PRIMARY KEY(user_id,day),FOREIGN KEY(user_id,day) REFERENCES companion_checkins(user_id,day) ON DELETE CASCADE);''')
    for uid in (1,2):
        for offset in (-15,-14,-13,-3,-2,-1,0,1):
            c.execute('INSERT INTO companion_checkins VALUES(?,?,15,0,\'planned\',\'time\')',(uid,(DAY+timedelta(days=offset)).isoformat()))
    yield c
    c.close()

def current(uid=1, goal=10, day=DAY):
    return cf.context(uid,day,[{'id':goal,'block':15}],{'available':15,'blocker':'time'},'deadline','Synthetic adjustment',[1,1])

def record(c, uid, goal, offset, rating='not_helpful'):
    day=DAY+timedelta(days=offset)
    r=current(uid,goal,day)
    cf.save(c,uid,day,r,r['token'],rating)


def test_prior_feedback_window_goal_user_and_today(db):
    for offset in (-15,-14,-13,0,1):
        record(db,1,10,offset)
    record(db,1,11,-1)
    record(db,2,20,-2)
    assert cf.prior_for_goal(db,1,DAY,[{'id':10}]) == {'time':{'not_tried':0,'helpful':0,'not_helpful':2}}
    assert cf.prior_for_goal(db,1,DAY,[{'id':11}])['time']['not_helpful']==1
    assert cf.prior_for_goal(db,2,DAY,[{'id':10}])=={}
    assert cf.prior_for_goal(db,1,DAY,[])=={}


def test_normal_same_user_write(db):
    record(db,1,10,0,'helpful')
    assert db.execute('SELECT user_id,goal_id,rating FROM companion_coaching_feedback').fetchall()==[(1,10,'helpful')]


def test_recomputed_other_user_context_rejects_replay(db):
    a=current(); b=current(2,20)
    with pytest.raises(RuntimeError):
        cf.save(db,2,DAY,b,a['token'],'helpful')
    assert db.execute('SELECT COUNT(*) FROM companion_coaching_feedback').fetchone()[0]==0


def test_reject_mismatched_uid_context_at_storage_boundary(db):
    r=current()
    with pytest.raises(RuntimeError):
        cf.save(db,2,DAY,r,r['token'],'helpful')
    assert db.execute('SELECT COUNT(*) FROM companion_coaching_feedback').fetchone()[0]==0


def test_reject_mismatched_day_context_at_storage_boundary(db):
    r=current()
    with pytest.raises(RuntimeError):
        cf.save(db,1,DAY+timedelta(days=1),r,r['token'],'helpful')
    assert db.execute('SELECT COUNT(*) FROM companion_coaching_feedback').fetchone()[0]==0
