"""Scoped privacy transaction contract; synthetic minimal schema, actual SQL catalog."""
import sqlite3

import pytest
from fastapi import HTTPException
from booking_store import BookingStore, revoke_companion


PURGED = ('companion_connector_tokens','companion_bookmarks','companion_memory',
          'companion_preferences','companion_turns','companion_goal_reviews',
          'companion_checkins','companion_step_events','companion_course_progress',
          'companion_enrollments','companion_reminder_prefs')
RETAINED = ('companion_provider_usage','companion_usage','companion_charges')
CLIENT = {'id':1,'role':'client'}
OWNER = {'id':3,'role':'owner'}


@pytest.fixture
def db():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    c.executescript('''
    CREATE TABLE users(id INTEGER PRIMARY KEY,role TEXT,email TEXT);
    INSERT INTO users VALUES(1,'client','a@example.test'),(2,'client','b@example.test'),(3,'owner','owner@example.test');
    CREATE TABLE slots(id INTEGER PRIMARY KEY,starts TEXT,ends TEXT);
    INSERT INTO slots VALUES(1,'start','end');
    CREATE TABLE appointments(id INTEGER PRIMARY KEY,slot_id INTEGER,status TEXT);
    INSERT INTO appointments VALUES(1,1,'completed'),(2,1,'completed');
    CREATE TABLE companion_intakes(user_id INTEGER PRIMARY KEY,appointment_id INTEGER,goal_id INTEGER);
    INSERT INTO companion_intakes VALUES(1,1,10),(2,2,20);
    CREATE TABLE companion_goals(id INTEGER PRIMARY KEY,user_id INTEGER);
    INSERT INTO companion_goals VALUES(10,1),(11,1),(20,2);
    CREATE TABLE companion_consents(user_id INTEGER);
    INSERT INTO companion_consents VALUES(1),(2);
    CREATE TABLE companion_memberships(user_id INTEGER PRIMARY KEY,renew INTEGER);
    INSERT INTO companion_memberships VALUES(1,1),(2,1);
    CREATE TABLE stripe_membership_orders(user_id INTEGER,status TEXT,revoked INTEGER,cancel_requested INTEGER,period_end INTEGER,renew INTEGER,generation INTEGER);
    INSERT INTO stripe_membership_orders VALUES(1,'active',0,0,100,1,7),(2,'active',0,0,100,1,7),(1,'canceled',0,0,0,0,4);
    CREATE TABLE stripe_intake_orders(user_id INTEGER,status TEXT,cancel_requested INTEGER);
    INSERT INTO stripe_intake_orders VALUES(1,'pending',0),(2,'pending',0),(1,'paid',0);
    CREATE TABLE outbox(recipient TEXT,kind TEXT,status TEXT);
    INSERT INTO outbox VALUES('a@example.test','companion_reminder','queued'),('b@example.test','companion_reminder','queued'),('a@example.test','receipt','queued'),('a@example.test','companion_reminder','simulated');
    ''')
    for table in PURGED+RETAINED:
        c.execute(f'CREATE TABLE {table}(user_id INTEGER)')
        c.execute(f'INSERT INTO {table} VALUES(1),(2)')
    c.commit()
    yield c
    c.close()


def snapshot(c):
    return tuple(c.iterdump())


def revoke(c,mode='withdraw',actor=CLIENT):
    with c:
        revoke_companion(BookingStore(c,'sqlite'),1,actor,mode)


@pytest.mark.parametrize('mode,actor', [('withdraw',CLIENT),('reset',CLIENT),('revoke',OWNER)])
def test_cleanup_scope_and_retention(db,mode,actor):
    revoke(db,mode,actor)
    for table in PURGED:
        assert [r[0] for r in db.execute(f'SELECT user_id FROM {table}')]==[2]
    for table in RETAINED:
        assert [r[0] for r in db.execute(f'SELECT user_id FROM {table} ORDER BY user_id')]==[1,2]
    assert [r[0] for r in db.execute('SELECT user_id FROM companion_intakes')]==[2]
    assert [r[0] for r in db.execute('SELECT id FROM companion_goals ORDER BY id')]==([20] if mode=='withdraw' else [11,20])
    assert [r[0] for r in db.execute('SELECT user_id FROM companion_consents ORDER BY user_id')]==([2] if mode=='withdraw' else [1,2])
    assert [tuple(r) for r in db.execute('SELECT * FROM companion_memberships ORDER BY user_id')]==[(1,0),(2,1)]
    assert [tuple(r) for r in db.execute('SELECT * FROM stripe_membership_orders ORDER BY rowid')]==[(1,'active',1,1,0,0,8),(2,'active',0,0,100,1,7),(1,'canceled',0,0,0,0,4)]
    assert [tuple(r) for r in db.execute('SELECT * FROM stripe_intake_orders ORDER BY rowid')]==[(1,'pending',1),(2,'pending',0),(1,'paid',0)]
    assert [r[0] for r in db.execute('SELECT status FROM outbox ORDER BY rowid')]==['suppressed','queued','queued','simulated']


def test_withdrawal_replay_is_idempotent(db):
    revoke(db)
    once = snapshot(db)
    revoke(db)
    assert snapshot(db)==once


@pytest.mark.parametrize('mode,actor,status', [('withdraw',OWNER,403),('reset',{'id':2,'role':'client'},403),('revoke',CLIENT,403),('invalid',CLIENT,400)])
def test_rejected_actor_has_no_side_effects(db,mode,actor,status):
    before = snapshot(db)
    with pytest.raises(HTTPException) as error:
        revoke(db,mode,actor)
    assert error.value.status_code==status
    assert snapshot(db)==before


def test_late_failure_rolls_back_all_earlier_deletions(db):
    db.execute("CREATE TRIGGER refuse_cancel BEFORE UPDATE ON companion_memberships BEGIN SELECT RAISE(ABORT,'fixture refusal'); END")
    before = snapshot(db)
    with pytest.raises(sqlite3.IntegrityError,match='fixture refusal'):
        revoke(db)
    assert snapshot(db)==before
