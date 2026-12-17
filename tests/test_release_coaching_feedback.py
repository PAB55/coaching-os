"""Synthetic feedback contract; no provider calls or production data."""
from datetime import date, timedelta
import sqlite3

import pytest
from coaching_feedback import context, save, summary, reply

TODAY = date(2026, 12, 16)


def current(uid=1, day=TODAY, available=15, goal=10, strategy='deadline',
            adjustment='Try a smaller block.', binding=(1, 1), blocker='time'):
    return context(uid, day, [{'id':goal,'block':15}],
                   {'available':available,'blocker':blocker}, strategy, adjustment, binding)


@pytest.fixture
def db():
    c = sqlite3.connect(':memory:')
    c.executescript('''PRAGMA foreign_keys=ON;
        CREATE TABLE companion_goals(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL);
        CREATE TABLE companion_checkins(user_id INTEGER,day TEXT,PRIMARY KEY(user_id,day));
        CREATE TABLE companion_coaching_feedback(user_id INTEGER NOT NULL,day TEXT NOT NULL,goal_id INTEGER NOT NULL REFERENCES companion_goals(id) ON DELETE CASCADE,blocker TEXT NOT NULL CHECK(blocker IN ('time','clarity','resources','schedule','none')),rating TEXT NOT NULL CHECK(rating IN ('not_tried','helpful','not_helpful')),token TEXT NOT NULL, tactic TEXT NOT NULL DEFAULT 'unspecified' CHECK(tactic IN ('unspecified','primary_v1','alternative_v1')),PRIMARY KEY(user_id,day),FOREIGN KEY(user_id,day) REFERENCES companion_checkins(user_id,day) ON DELETE CASCADE);
        INSERT INTO companion_goals VALUES(10,1),(20,2);''')
    for uid in (1,2):
        for offset in (-14,-13,0,1):
            c.execute('INSERT INTO companion_checkins VALUES(?,?)',(uid,(TODAY+timedelta(days=offset)).isoformat()))
    yield c
    c.close()


@pytest.mark.parametrize('available',[0,-1])
def test_no_assignment_no_feedback(available):
    assert current(available=available) is None
    assert context(1,TODAY,[],{'available':15,'blocker':'time'},'deadline','x',None) is None
    assert context(1,TODAY,[{'id':10,'block':15}],None,'deadline','x',None) is None


@pytest.mark.parametrize('change',[{'uid':2},{'day':TODAY+timedelta(days=1)},
    {'available':5},{'goal':20},{'strategy':'fit'},{'adjustment':'Changed'},{'binding':(1,2)},{'blocker':'clarity'}])
def test_context_changes_fence_old_feedback(db,change):
    old = current()
    new = current(**change)
    assert old['token'] != new['token']
    before = db.total_changes
    with pytest.raises(RuntimeError,match='Recommendation changed'):
        save(db,1,TODAY,new,old['token'],'helpful')
    assert db.total_changes == before


def test_rating_validation_and_one_per_day(db):
    row = current()
    with pytest.raises(ValueError):
        save(db,1,TODAY,row,row['token'],'excellent')
    save(db,1,TODAY,row,row['token'],'not_tried')
    save(db,1,TODAY,row,row['token'],'helpful')
    assert summary(db,1,TODAY)=={'time':{'not_tried':0,'helpful':1,'not_helpful':0}}
    assert 'not a causal effectiveness estimate' in reply(summary(db,1,TODAY))


def test_window_and_user_scope(db):
    for uid,offset,goal in ((1,-14,10),(1,-13,10),(1,0,10),(1,1,10),(2,0,20)):
        day=TODAY+timedelta(days=offset)
        row=current(uid=uid,day=day,goal=goal)
        save(db,uid,day,row,row['token'],'not_helpful')
    assert summary(db,1,TODAY)['time']['not_helpful']==2
    assert summary(db,2,TODAY)['time']['not_helpful']==1
    assert summary(db,3,TODAY)=={}


def test_cascade_and_scoped_delete(db):
    for uid,goal in ((1,10),(2,20)):
        row=current(uid=uid,goal=goal)
        save(db,uid,TODAY,row,row['token'],'helpful')
    db.execute('DELETE FROM companion_checkins WHERE user_id=? AND day=?',(1,TODAY.isoformat()))
    assert summary(db,1,TODAY)=={} and summary(db,2,TODAY)
    db.execute('DELETE FROM companion_goals WHERE id=20')
    assert summary(db,2,TODAY)=={}
