"""Exercise the actual progress SQL catalog against the relevant checked-in DDL."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
import sqlite3
from threading import Barrier

import pytest
from fastapi import HTTPException
from booking_store import BookingStore
from goal_progress import set_completion

ROOT = Path(__file__).resolve().parents[1]
DAY = date(2026, 12, 15)


def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    return db


@pytest.fixture
def database(tmp_path):
    path = tmp_path/'progress.sqlite3'
    with connect(path) as db:
        for file, names in [('schema.sql', ['users']), ('companion.sql', ['companion_goals','companion_steps']), ('engagement.sql', ['companion_step_events'])]:
            source = (ROOT/file).read_text().splitlines()
            for name in names:
                ddl = [line for line in source if line.startswith('CREATE TABLE IF NOT EXISTS '+name+'(')]
                assert len(ddl)==1 and ddl[0].endswith(';')
                db.execute(ddl[0])
        db.execute("INSERT INTO users(id,email,name,password,role) VALUES(1,'a@example.test','A','fixture','client'),(2,'b@example.test','B','fixture','client')")
        db.execute("INSERT INTO companion_goals(id,user_id,domain,days,minutes,created,due) VALUES(10,1,'routine',14,30,'2026-12-15','2026-12-28'),(20,2,'routine',14,30,'2026-12-15','2026-12-28')")
        db.execute("INSERT INTO companion_steps VALUES(10,0,'2026-12-16',0),(20,0,'2026-12-16',0)")
    db.close()
    return path


def change(db, done=1, uid=1, gid=10, ordinal=0):
    return set_completion(BookingStore(db,'sqlite'),uid,gid,ordinal,done,DAY)


def state(db):
    return db.execute('SELECT done FROM companion_steps WHERE goal_id=10').fetchone()[0], [tuple(r) for r in db.execute('SELECT user_id,goal_id,ordinal,done,day FROM companion_step_events ORDER BY id')]


def test_complete_duplicate_and_reopen(database):
    with connect(database) as db:
        assert change(db)
        assert not change(db)
        assert change(db,0)
        assert not change(db,0)
        assert state(db)==(0,[(1,10,0,1,DAY.isoformat()),(1,10,0,0,DAY.isoformat())])
    db.close()


@pytest.mark.parametrize('kwargs,status',[({'gid':20},404),({'ordinal':1},400),({'done':True},400),({'done':2},400)])
def test_scope_and_validation(database,kwargs,status):
    with connect(database) as db:
        with pytest.raises(HTTPException) as exc:change(db,**kwargs)
        assert exc.value.status_code==status
        assert state(db)==(0,[])
    db.close()


def test_event_failure_rolls_back(database):
    with connect(database) as db:
        db.execute("CREATE TRIGGER refuse_event BEFORE INSERT ON companion_step_events BEGIN SELECT RAISE(ABORT,'fixture refusal'); END")
        with pytest.raises(sqlite3.IntegrityError):
            with db:change(db)
        assert state(db)==(0,[])
    db.close()


def test_concurrent_duplicate(database):
    barrier=Barrier(2)
    def worker(_):
        db=connect(database)
        try:
            barrier.wait(timeout=5)
            with db:
                db.execute('BEGIN IMMEDIATE')
                return change(db)
        finally:db.close()
    with ThreadPoolExecutor(2) as pool:assert sorted(pool.map(worker,(0,1)))==[False,True]
    with connect(database) as db:assert state(db)==(1,[(1,10,0,1,DAY.isoformat())])
    db.close()


def test_goal_deletion_cascades_events(database):
    with connect(database) as db:
        assert change(db)
        db.execute('DELETE FROM companion_goals WHERE id=10')
        assert db.execute('SELECT COUNT(*) FROM companion_step_events').fetchone()[0]==0
    db.close()
