"""Withdrawal against the actual initialized application schema and foreign keys."""
import sqlite3

import pytest
import app as a
from booking_store import BookingStore, revoke_companion
from test_workflows import env

DAY = '2026-12-16'
PURGED = (
    'companion_intakes','companion_consents','companion_goals',
    'companion_connector_tokens','companion_bookmarks','companion_memory',
    'companion_preferences','companion_turns','companion_goal_reviews',
    'companion_checkins','companion_step_events','companion_course_progress',
    'companion_enrollments','companion_reminder_prefs',
)
RETAINED = ('companion_provider_usage','companion_usage','companion_charges')


def seed(c, email, offset, payment):
    uid = c.execute('SELECT id FROM users WHERE email=?',(email,)).fetchone()['id']
    slot = c.execute("INSERT INTO slots(starts,ends,kind) VALUES(?,?,'discovery')",
                     (f'2035-01-{offset:02d}T12:00:00+00:00',f'2035-01-{offset:02d}T12:30:00+00:00')).lastrowid
    aid = c.execute("INSERT INTO appointments(user_id,slot_id,status) VALUES(?,?,'booked')",(uid,slot)).lastrowid
    gid = c.execute("INSERT INTO companion_goals(user_id,domain,days,minutes,created,due) VALUES(?,'routine',14,30,?,?)",(uid,DAY,DAY)).lastrowid
    c.execute('INSERT INTO companion_steps(goal_id,ordinal,due,done) VALUES(?,0,?,1)',(gid,DAY))
    c.execute("INSERT INTO companion_intakes(user_id,appointment_id,version,goal_id) VALUES(?,?,'fixture',?)",(uid,aid,gid))
    c.execute("INSERT INTO companion_consents VALUES(?,'fixture',1)",(uid,))
    c.execute('INSERT INTO companion_memberships VALUES(?,2900,100,1,1)',(uid,))
    c.execute('INSERT INTO companion_charges VALUES(?,1,2900,1)',(uid,))
    c.execute('INSERT INTO companion_usage VALUES(?,?,1)',(uid,DAY))
    c.execute('INSERT INTO companion_provider_usage VALUES(?,?,1)',(uid,DAY))
    c.execute("INSERT INTO companion_memory VALUES(?,1,?,?, 'next',1)",(uid,f'nonce-{uid}',gid))
    c.execute("INSERT INTO companion_preferences VALUES(?,'warm','brief','example','gentle')",(uid,))
    c.execute("INSERT INTO companion_bookmarks VALUES(?,?,'next',1)",(uid,gid))
    c.execute("INSERT INTO companion_turns(user_id,topic,reply,created) VALUES(?,'goal','fixture',1)",(uid,))
    c.execute("INSERT INTO companion_goal_reviews VALUES(?,?,?,1,'keep',1,0)",(gid,uid,DAY))
    c.execute("INSERT INTO companion_checkins VALUES(?,?,15,5,'worked','none')",(uid,DAY))
    c.execute('INSERT INTO companion_step_events(user_id,goal_id,ordinal,done,day) VALUES(?,?,0,1,?)',(uid,gid,DAY))
    c.execute("INSERT INTO companion_enrollments VALUES(?,'fixture-course')",(uid,))
    c.execute("INSERT INTO companion_course_progress VALUES(?,'fixture-course',0)",(uid,))
    c.execute("INSERT INTO companion_reminder_prefs(user_id,cadence) VALUES(?,'daily')",(uid,))
    c.execute("INSERT INTO companion_connector_tokens VALUES(?,'chatgpt',?,100,?,0,'fixture')",(uid,f'digest-{uid}',aid))
    c.execute("INSERT INTO outbox(recipient,kind,body,event_key) VALUES(?,'companion_reminder','fixture',?)",(email,f'privacy-fixture-{uid}'))
    if payment=='demo':
        c.execute('INSERT INTO companion_intake_payments(appointment_id,user_id,amount,created) VALUES(?,?,9900,1)',(aid,uid))
    else:
        c.execute("INSERT INTO stripe_intake_orders(id,user_id,slot_id,amount,created,expires,status,appointment_id) VALUES(?,?,?,9900,1,100,'booked',?)",(f'privacy-{uid}',uid,slot,aid))
        c.execute("INSERT INTO stripe_membership_orders(id,user_id,amount,created,expires,appointment_id,revision,status,period_end,renew,generation) VALUES(?,?,2900,1,100,?,0,'active',100,1,7)",(f'membership-{uid}',uid,aid))
    return uid,aid,gid


def count(c, table, uid):
    return c.execute(f'SELECT COUNT(*) FROM {table} WHERE user_id=?',(uid,)).fetchone()[0]


@pytest.mark.parametrize('payment',['demo','stripe'])
def test_full_schema_withdrawal(env,payment):
    with a.db(True) as c:
        uid,aid,gid=seed(c,'client@example.test',1,payment)
        other,other_aid,other_gid=seed(c,'other@example.test',2,payment)
        assert c.execute('PRAGMA foreign_keys').fetchone()[0]==1
        assert not c.execute('PRAGMA foreign_key_check').fetchall()
    with a.db(True) as c:
        revoke_companion(BookingStore(c,'sqlite'),uid,{'id':uid,'role':'client'},'withdraw')
    with a.db() as c:
        for table in PURGED:
            assert count(c,table,uid)==0,table
            assert count(c,table,other)==1,table
        for table in RETAINED:
            assert count(c,table,uid)==count(c,table,other)==1,table
        assert not c.execute('SELECT 1 FROM companion_steps WHERE goal_id=?',(gid,)).fetchone()
        assert c.execute('SELECT 1 FROM companion_steps WHERE goal_id=?',(other_gid,)).fetchone()
        assert c.execute('SELECT status FROM appointments WHERE id=?',(aid,)).fetchone()[0]=='cancelled'
        assert c.execute('SELECT status FROM appointments WHERE id=?',(other_aid,)).fetchone()[0]=='booked'
        assert c.execute('SELECT renew FROM companion_memberships WHERE user_id=?',(uid,)).fetchone()[0]==0
        assert c.execute('SELECT status FROM outbox WHERE event_key=?',(f'privacy-fixture-{uid}',)).fetchone()[0]=='suppressed'
        assert c.execute('SELECT status FROM outbox WHERE event_key=?',(f'privacy-fixture-{other}',)).fetchone()[0]=='queued'
        if payment=='demo':
            assert c.execute('SELECT refunded FROM companion_intake_payments WHERE appointment_id=?',(aid,)).fetchone()[0]>=1
            assert c.execute('SELECT refunded FROM companion_intake_payments WHERE appointment_id=?',(other_aid,)).fetchone()[0] is None
        else:
            assert c.execute('SELECT status FROM stripe_intake_orders WHERE appointment_id=?',(aid,)).fetchone()[0]=='refund_due'
            assert c.execute('SELECT status FROM stripe_intake_orders WHERE appointment_id=?',(other_aid,)).fetchone()[0]=='booked'
            assert tuple(c.execute('SELECT revoked,cancel_requested,period_end,renew,generation FROM stripe_membership_orders WHERE user_id=?',(uid,)).fetchone())==(1,1,0,0,8)
            assert tuple(c.execute('SELECT revoked,cancel_requested,period_end,renew,generation FROM stripe_membership_orders WHERE user_id=?',(other,)).fetchone())==(0,0,100,1,7)
        assert not c.execute('PRAGMA foreign_key_check').fetchall()


@pytest.mark.parametrize('payment',['demo','stripe'])
def test_full_schema_withdrawal_rollback(env,payment):
    with a.db(True) as c:
        uid,aid,gid=seed(c,'client@example.test',1,payment)
        c.execute("CREATE TRIGGER fixture_refusal BEFORE UPDATE ON companion_memberships BEGIN SELECT RAISE(ABORT,'fixture refusal'); END")
    with a.db() as c:
        before=tuple(c.iterdump())
    with pytest.raises(sqlite3.IntegrityError,match='fixture refusal'):
        with a.db(True) as c:
            revoke_companion(BookingStore(c,'sqlite'),uid,{'id':uid,'role':'client'},'withdraw')
    with a.db() as c:
        assert tuple(c.iterdump())==before
        assert not c.execute('PRAGMA foreign_key_check').fetchall()
