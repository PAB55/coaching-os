"""Synthetic tactic attribution contract; no inference from legacy feedback."""
from datetime import date, timedelta
import sqlite3

import pytest
from coaching_feedback import migrate, context, save, summary, tactic_summary, tactic_reply

DAY = date(2026, 12, 16)


@pytest.fixture
def db():
    c = sqlite3.connect(':memory:')
    c.executescript('''PRAGMA foreign_keys=ON;
        CREATE TABLE companion_goals(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL);
        INSERT INTO companion_goals VALUES(10,1),(20,2);
        CREATE TABLE companion_checkins(user_id INTEGER,day TEXT,PRIMARY KEY(user_id,day));
        CREATE TABLE companion_coaching_feedback(user_id INTEGER NOT NULL,day TEXT NOT NULL,goal_id INTEGER NOT NULL REFERENCES companion_goals(id) ON DELETE CASCADE,blocker TEXT NOT NULL CHECK(blocker IN ('time','clarity','resources','schedule','none')),rating TEXT NOT NULL CHECK(rating IN ('not_tried','helpful','not_helpful')),token TEXT NOT NULL,PRIMARY KEY(user_id,day),FOREIGN KEY(user_id,day) REFERENCES companion_checkins(user_id,day) ON DELETE CASCADE);''')
    for uid in (1,2):
        for offset in (-14,-13,-1,0,1):
            c.execute('INSERT INTO companion_checkins VALUES(?,?)',(uid,(DAY+timedelta(days=offset)).isoformat()))
    yield c
    c.close()


def recommendation(uid=1, day=DAY, alternative=False, blocker='time'):
    return context(uid,day,[{'id':uid*10,'block':5}],{'available':5,'blocker':blocker},'deadline','Synthetic adjustment',[1,1],alternative)


def record(c, uid=1, offset=0, rating='helpful', tactic='primary_v1', alternative=False, blocker='time'):
    day=DAY+timedelta(days=offset)
    row=recommendation(uid,day,alternative,blocker)
    save(c,uid,day,row,row['token'],rating,tactic)


def test_legacy_migration_and_idempotence(db):
    db.execute('INSERT INTO companion_coaching_feedback VALUES(?,?,?,?,?,?)',(1,DAY.isoformat(),10,'time','helpful','old'))
    migrate(db); migrate(db)
    assert db.execute('SELECT tactic FROM companion_coaching_feedback').fetchone()==('unspecified',)
    assert tactic_summary(db,1,DAY)=={}
    assert summary(db,1,DAY)['time']['helpful']==1


@pytest.mark.parametrize('rating,tactic,alternative',[
    ('helpful','alternative_v1',False),('helpful','invented',True),
    ('not_tried','primary_v1',False),('not_tried','alternative_v1',True)])
def test_reject_unoffered_or_untried_tactic(db,rating,tactic,alternative):
    migrate(db)
    with pytest.raises(ValueError):
        record(db,rating=rating,tactic=tactic,alternative=alternative)
    assert db.execute('SELECT COUNT(*) FROM companion_coaching_feedback').fetchone()==(0,)


def test_option_changes_invalidate_token(db):
    migrate(db)
    first=recommendation(); changed=recommendation(alternative=True)
    assert first['token']!=changed['token']
    with pytest.raises(RuntimeError):
        save(db,1,DAY,changed,first['token'],'helpful','primary_v1')


def test_scoped_window_and_attribution(db):
    migrate(db)
    record(db,offset=-14);record(db,offset=-13)
    record(db,offset=-1,tactic='alternative_v1',alternative=True,rating='not_helpful')
    record(db,tactic='unspecified');record(db,offset=1);record(db,uid=2)
    counts=tactic_summary(db,1,DAY)
    assert counts=={'time':{'primary_v1':{'not_tried':0,'helpful':1,'not_helpful':0},'alternative_v1':{'not_tried':0,'helpful':0,'not_helpful':1}}}
    assert 'do not establish comparative effectiveness' in tactic_reply(counts)
    assert tactic_summary(db,2,DAY)['time']['primary_v1']['helpful']==1
    assert tactic_summary(db,3,DAY)=={}
    assert summary(db,1,DAY)['time']['helpful']==2


def test_daily_replacement_and_cascade(db):
    migrate(db)
    record(db);record(db,tactic='alternative_v1',alternative=True);record(db,uid=2)
    assert 'primary_v1' not in tactic_summary(db,1,DAY)['time']
    db.execute('DELETE FROM companion_checkins WHERE user_id=1 AND day=?',(DAY.isoformat(),))
    assert tactic_summary(db,1,DAY)=={} and tactic_summary(db,2,DAY)
    db.execute('DELETE FROM companion_goals WHERE id=20')
    assert tactic_summary(db,2,DAY)=={}


def test_database_check_rejects_unknown_tactic(db):
    migrate(db);record(db)
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE companion_coaching_feedback SET tactic='invented'")
