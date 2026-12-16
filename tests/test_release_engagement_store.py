"""Run shared engagement mutations against the relevant checked-in SQLite DDL."""
from datetime import date
from pathlib import Path
import sqlite3

import pytest
from fastapi import HTTPException
from booking_store import BookingStore
import engagement_store as service

ROOT = Path(__file__).resolve().parents[1]
DAY = date(2026, 12, 16)


@pytest.fixture
def db():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    for file, names in [('schema.sql', ['users', 'outbox']), ('engagement.sql', ['companion_checkins', 'companion_reminder_prefs', 'companion_course_catalog', 'companion_enrollments', 'companion_course_progress'])]:
        lines = (ROOT/file).read_text().splitlines()
        for name in names:
            ddl = [line for line in lines if line.startswith('CREATE TABLE IF NOT EXISTS '+name+'(')]
            assert len(ddl)==1 and ddl[0].endswith(';')
            c.execute(ddl[0])
    c.execute('ALTER TABLE companion_reminder_prefs ADD COLUMN hour INTEGER NOT NULL DEFAULT 9 CHECK(hour BETWEEN 8 AND 20)')
    c.execute('ALTER TABLE companion_reminder_prefs ADD COLUMN weekday INTEGER NOT NULL DEFAULT 0 CHECK(weekday BETWEEN 0 AND 6)')
    c.execute("INSERT INTO users(id,email,name,password,role) VALUES(1,'a@example.test','A','fixture','client'),(2,'b@example.test','B','fixture','client')")
    c.execute("INSERT INTO companion_course_catalog VALUES('fixture-v1',1),('hidden-v1',0)")
    c.commit()
    yield c
    c.close()


def test_checkin_replaces_same_day(db):
    with db:
        s=BookingStore(db,'sqlite')
        service.checkin(s,1,DAY,0,0,'planned','time')
        service.checkin(s,1,DAY,30,15,'worked','none')
        service.checkin(s,2,DAY,10,5,'worked','none')
    assert [tuple(r) for r in db.execute('SELECT user_id,available,worked FROM companion_checkins ORDER BY user_id')]==[(1,30,15),(2,10,5)]


@pytest.mark.parametrize('available,worked,status,blocker',[(True,0,'planned','none'),(121,0,'planned','none'),(0,241,'planned','none'),(0,0,'invalid','none'),(0,0,'planned','invalid')])
def test_invalid_checkin(db,available,worked,status,blocker):
    with pytest.raises(HTTPException) as exc:
        service.checkin(BookingStore(db,'sqlite'),1,DAY,available,worked,status,blocker)
    assert exc.value.status_code==400
    assert db.execute('SELECT count(*) FROM companion_checkins').fetchone()[0]==0


def test_reminder_optout_is_atomic_and_scoped(db):
    with db:
        s=BookingStore(db,'sqlite')
        service.reminders(s,1,'weekly',12,3)
        service.reminders(s,2,'daily')
        db.executemany('INSERT INTO outbox(recipient,kind,body,event_key) VALUES(?,?,?,?)', [('a@example.test','companion_reminder','fixture','a'),('b@example.test','companion_reminder','fixture','b'),('a@example.test','appointment','fixture','c')])
    with pytest.raises(RuntimeError):
        with db:
            service.reminders(s,1,'off')
            raise RuntimeError('rollback')
    assert db.execute('SELECT cadence FROM companion_reminder_prefs WHERE user_id=1').fetchone()[0]=='weekly'
    assert db.execute("SELECT status FROM outbox WHERE event_key='a'").fetchone()[0]=='queued'
    with db: service.reminders(s,1,'off')
    assert [tuple(r) for r in db.execute('SELECT event_key,status FROM outbox ORDER BY event_key')]==[('a','suppressed'),('b','queued'),('c','queued')]
    assert db.execute('SELECT user_id FROM companion_reminder_prefs').fetchone()[0]==2


def test_course_replay_and_isolation(db):
    s=BookingStore(db,'sqlite')
    with db:
        assert service.enroll(s,1,'fixture-v1')
        assert not service.enroll(s,1,'fixture-v1')
        assert service.lesson(s,1,'fixture-v1',0,1,3)
        assert not service.lesson(s,1,'fixture-v1',0,1,3)
        with pytest.raises(HTTPException) as exc:service.lesson(s,2,'fixture-v1',0,0,3)
        assert exc.value.status_code==403
        assert service.lesson(s,1,'fixture-v1',0,0,3)
        assert not service.lesson(s,1,'fixture-v1',0,0,3)
    assert db.execute('SELECT count(*) FROM companion_course_progress').fetchone()[0]==0


def test_disabled_course_and_invalid_lesson(db):
    s=BookingStore(db,'sqlite')
    with db:
        with pytest.raises(HTTPException) as exc:service.enroll(s,1,'hidden-v1')
        assert exc.value.status_code==404
        service.enroll(s,1,'fixture-v1')
        with pytest.raises(HTTPException) as exc:service.lesson(s,1,'fixture-v1',3,1,3)
        assert exc.value.status_code==400
        db.execute("UPDATE companion_course_catalog SET enabled=0 WHERE course='fixture-v1'")
        with pytest.raises(HTTPException) as exc:service.lesson(s,1,'fixture-v1',0,1,3)
        assert exc.value.status_code==404
