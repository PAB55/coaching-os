"""Observed outcomes never treat missing days or reported status as causal evidence."""
from datetime import date, timedelta
import sqlite3

import pytest
from coaching_outcomes import review, reply

TODAY = date(2026, 12, 16)


@pytest.fixture
def db():
    c = sqlite3.connect(':memory:')
    c.execute('CREATE TABLE companion_checkins(user_id INTEGER,day TEXT,blocker TEXT,status TEXT,worked INTEGER,PRIMARY KEY(user_id,day))')
    yield c
    c.close()


def add(c, offset, blocker='none', status='planned', worked=0, uid=1):
    c.execute('INSERT INTO companion_checkins VALUES(?,?,?,?,?)',
              (uid, (TODAY + timedelta(days=offset)).isoformat(), blocker, status, worked))


def test_followup_separate_metrics(db):
    add(db, -4, 'time')
    add(db, -3, 'time', 'finished', 0)
    add(db, -2, 'none', 'worked', 15)
    assert review(db, 1, TODAY) == [{'blocker':'time','observations':2,'followup':2,'worked':1,'finished':1,'missing':0}]
    assert 'not evidence' in reply(review(db, 1, TODAY))


def test_gap_does_not_bridge_to_next_observed_day(db):
    add(db, -3, 'clarity')
    add(db, -1, 'none', 'finished', 30)
    assert review(db, 1, TODAY) == [{'blocker':'clarity','observations':1,'followup':0,'worked':0,'finished':0,'missing':1}]


def test_today_excluded_as_exposure_but_included_as_outcome(db):
    add(db, -1, 'resources')
    add(db, 0, 'schedule', 'finished', 20)
    add(db, 1, 'none', 'finished', 20)
    assert review(db, 1, TODAY) == [{'blocker':'resources','observations':1,'followup':1,'worked':1,'finished':1,'missing':0}]


def test_window_and_scope(db):
    add(db, -14, 'time')
    add(db, -13, 'clarity')
    add(db, -12, 'none', 'worked', 12, uid=2)
    add(db, -11, 'schedule', uid=2)
    assert review(db, 1, TODAY) == [{'blocker':'clarity','observations':1,'followup':0,'worked':0,'finished':0,'missing':1}]
    assert review(db, 3, TODAY) == []


@pytest.mark.parametrize('status,worked,expected_work,expected_finish', [('planned',0,0,0),('worked',0,0,0),('planned',5,1,0),('finished',0,0,1)])
def test_status_and_minutes_not_conflated(db,status,worked,expected_work,expected_finish):
    add(db, -1, 'time')
    add(db, 0, 'none', status, worked)
    before=db.total_changes
    row=review(db,1,TODAY)[0]
    assert (row['worked'],row['finished'],row['followup'])==(expected_work,expected_finish,1)
    assert db.total_changes==before


def test_empty_or_unrecognized_obstacles(db):
    add(db,-1,'unknown')
    add(db,0,'none')
    assert review(db,1,TODAY)==[]
    assert 'No coaching effect can be estimated' in reply([])
