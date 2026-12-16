from datetime import date, timedelta
import sqlite3

import pytest
from progress_insights import review, reply

TODAY=date(2026,12,16)


@pytest.fixture
def db():
    c=sqlite3.connect(':memory:')
    c.execute('CREATE TABLE companion_checkins(user_id INTEGER,day TEXT,worked INTEGER,blocker TEXT,PRIMARY KEY(user_id,day))')
    yield c
    c.close()


def add(c,offset,worked=15,blocker='none',uid=1):
    c.execute('INSERT INTO companion_checkins VALUES(?,?,?,?)',(uid,(TODAY+timedelta(days=offset)).isoformat(),worked,blocker))


def test_empty_and_other_user(db):
    add(db,0,90,'time',2)
    assert review(db,1,TODAY)['recent']=={'days':0,'minutes':0}
    assert 'Missing days are unknown' in reply(review(db,1,TODAY))


def test_boundary_and_sparse_data(db):
    for offset in (-14,-13,-7,-6,0,1):add(db,offset)
    result=review(db,1,TODAY)
    assert result['recent']==result['prior']=={'days':2,'minutes':30}
    assert not result['comparable'] and 'no week-to-week change is inferred' in reply(result)


@pytest.mark.parametrize('recent,prior,delta',[(20,10,'+70'),(10,20,'-70'),(0,0,'+0')])
def test_complete_weeks(db,recent,prior,delta):
    for offset in range(-13,1):add(db,offset,recent if offset>=-6 else prior)
    data=review(db,1,TODAY)
    assert data['comparable'] and f'changed by {delta} minutes' in reply(data)


def test_recurring_explicit_obstacles(db):
    for offset,blocker in enumerate(['time','clarity','time','clarity','resources','none','unknown']):add(db,offset-6,0,blocker)
    add(db,-7,20,'resources')
    before=db.total_changes
    result=review(db,1,TODAY)
    assert [(r['blocker'],r['days']) for r in result['recurring']]==[('clarity',2),('time',2)]
    assert 'future available work block' in reply(result) and 'selected clarity on 2' in reply(result)
    assert db.total_changes==before


def test_current_zero_work_is_observed_not_missing(db):
    add(db,0,0)
    assert '1 of 7 check-in days, 0 self-reported minutes' in reply(review(db,1,TODAY))
