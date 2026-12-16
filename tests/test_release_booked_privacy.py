"""Booked intake withdrawal: refund evidence, ownership and atomicity."""
import sqlite3

import pytest
from fastapi import HTTPException
from booking_store import BookingStore, revoke_companion


@pytest.fixture
def db():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    c.executescript('''
    CREATE TABLE users(id INTEGER PRIMARY KEY,role TEXT,email TEXT);
    INSERT INTO users VALUES(1,'client','a@example.test'),(2,'client','b@example.test');
    CREATE TABLE slots(id INTEGER PRIMARY KEY,starts TEXT,ends TEXT);
    INSERT INTO slots VALUES(1,'start','end');
    CREATE TABLE appointments(id INTEGER PRIMARY KEY,user_id INTEGER,slot_id INTEGER,status TEXT);
    INSERT INTO appointments VALUES(1,1,1,'booked'),(2,2,1,'booked');
    CREATE TABLE companion_intakes(user_id INTEGER PRIMARY KEY,appointment_id INTEGER,goal_id INTEGER);
    INSERT INTO companion_intakes VALUES(1,1,NULL),(2,2,NULL);
    CREATE TABLE companion_memberships(user_id INTEGER PRIMARY KEY,renew INTEGER);
    INSERT INTO companion_memberships VALUES(1,1),(2,1);
    CREATE TABLE stripe_membership_orders(user_id INTEGER,status TEXT,revoked INTEGER,cancel_requested INTEGER,period_end INTEGER,renew INTEGER,generation INTEGER);
    CREATE TABLE stripe_intake_orders(user_id INTEGER,status TEXT,cancel_requested INTEGER,appointment_id INTEGER);
    CREATE TABLE companion_intake_payments(appointment_id INTEGER PRIMARY KEY,refunded INTEGER);
    CREATE TABLE outbox(recipient TEXT,kind TEXT,status TEXT);
    CREATE TABLE companion_goals(id INTEGER PRIMARY KEY,user_id INTEGER);
    ''')
    for table in ('companion_connector_tokens','companion_bookmarks','companion_memory',
                  'companion_preferences','companion_turns','companion_goal_reviews',
                  'companion_checkins','companion_step_events','companion_course_progress',
                  'companion_enrollments','companion_reminder_prefs','companion_consents'):
        c.execute(f'CREATE TABLE {table}(user_id INTEGER)')
        c.execute(f'INSERT INTO {table} VALUES(1),(2)')
    c.commit()
    yield c
    c.close()


CLIENT = {'id':1,'role':'client'}
OWNER = {'id':3,'role':'owner'}


def seed_payment(c,kind):
    with c:
        if kind=='stripe':
            c.execute("INSERT INTO stripe_intake_orders VALUES(1,'booked',0,1),(2,'booked',0,2)")
        else:
            c.execute('INSERT INTO companion_intake_payments VALUES(1,NULL),(2,NULL)')


@pytest.mark.parametrize('kind',['stripe','demo'])
@pytest.mark.parametrize('mode,actor',[('withdraw',CLIENT),('reset',CLIENT),('revoke',OWNER)])
def test_booked_intake_cleanup(db,kind,mode,actor):
    seed_payment(db,kind)
    with db:
        revoke_companion(BookingStore(db,'sqlite'),1,actor,mode)
    assert [r[0] for r in db.execute('SELECT status FROM appointments ORDER BY id')]==['cancelled','booked']
    assert [r[0] for r in db.execute('SELECT user_id FROM companion_intakes')]==[2]
    if kind=='stripe':
        assert [r[0] for r in db.execute('SELECT status FROM stripe_intake_orders ORDER BY appointment_id')]==['refund_due','booked']
    else:
        refunded = [r[0] for r in db.execute('SELECT refunded FROM companion_intake_payments ORDER BY appointment_id')]
        assert isinstance(refunded[0],int) and refunded[0]>0 and refunded[1] is None
    before = tuple(db.iterdump())
    with db:
        revoke_companion(BookingStore(db,'sqlite'),1,CLIENT,'withdraw')
    if mode=='withdraw':
        assert tuple(db.iterdump())==before


@pytest.mark.parametrize('kind',['stripe','demo'])
def test_late_failure_restores_booking_and_payment(db,kind):
    seed_payment(db,kind)
    db.execute("CREATE TRIGGER refuse_cancel BEFORE UPDATE ON companion_memberships BEGIN SELECT RAISE(ABORT,'fixture refusal'); END")
    before = tuple(db.iterdump())
    with pytest.raises(sqlite3.IntegrityError,match='fixture refusal'):
        with db:
            revoke_companion(BookingStore(db,'sqlite'),1,CLIENT,'withdraw')
    assert tuple(db.iterdump())==before


@pytest.mark.parametrize('mode,actor',[('withdraw',CLIENT),('reset',CLIENT),('revoke',OWNER)])
def test_mismatched_appointment_cannot_be_cancelled(db,mode,actor):
    with db:
        db.execute('UPDATE companion_intakes SET appointment_id=2 WHERE user_id=1')
    before = tuple(db.iterdump())
    with pytest.raises(HTTPException) as error:
        with db:
            revoke_companion(BookingStore(db,'sqlite'),1,actor,mode)
    assert error.value.status_code==409
    assert tuple(db.iterdump())==before
