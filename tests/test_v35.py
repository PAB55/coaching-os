"""Shared companion revocation: scope, rollback and checkout race."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date,datetime,timedelta,timezone
from threading import Barrier
import pytest
from fastapi import HTTPException
import app as a
import planner
import onboarding as ob
from booking_store import BookingStore,revoke_companion,reserve_intake,finalize_paid_intake
from test_workflows import env,login
from test_companion import setup,post
from test_v30 import issue,extract,call


def test_withdraw_rollback_and_account_scope(env):
    c=login('client@example.test',env);setup(c,env);raw=extract(issue(c,env))
    with a.db(True) as d:
        u=dict(a.one(d,"SELECT * FROM users WHERE email='client@example.test'"))
        other=dict(a.one(d,"SELECT * FROM users WHERE email='other@example.test'"))
        uid=u['id'];oid=other['id'];p=ob.profile(d,uid)
        planner.make_plan(d,oid,'routine',14,30,date.today())
        d.execute("INSERT INTO stripe_membership_orders(id,user_id,amount,created,expires,appointment_id,revision,status,period_end,renew) VALUES('fixture',?,?,1,2,?,?,'active',9999999999,1)",(uid,2900,p['appointment_id'],p['revision']))
        d.execute("INSERT INTO outbox(recipient,kind,body,event_key) VALUES(?,'companion_reminder','fixture','privacy-fixture')",(u['email'],))
        with pytest.raises(HTTPException) as e:revoke_companion(BookingStore(d,'sqlite'),uid,other,'withdraw')
        assert e.value.status_code==403
    with pytest.raises(RuntimeError,match='rollback'):
        with a.db(True) as d:
            revoke_companion(BookingStore(d,'sqlite'),uid,u,'withdraw');raise RuntimeError('rollback')
    with a.db(True) as d:
        assert ob.profile(d,uid) and a.scalar(d,'SELECT count(*) FROM companion_connector_tokens WHERE user_id=?',uid)==1
        assert a.one(d,"SELECT revoked FROM stripe_membership_orders WHERE id='fixture'")['revoked']==0
        for _ in range(2):revoke_companion(BookingStore(d,'sqlite'),uid,u,'withdraw')
        assert ob.profile(d,uid) is None
        for table in ('companion_connector_tokens','companion_goals','companion_consents'):
            assert a.scalar(d,f'SELECT count(*) FROM {table} WHERE user_id=?',uid)==0
        assert a.scalar(d,'SELECT count(*) FROM companion_goals WHERE user_id=?',oid)==1
        assert a.scalar(d,'SELECT count(*) FROM companion_charges WHERE user_id=?',uid)==1
        r=a.one(d,"SELECT * FROM stripe_membership_orders WHERE id='fixture'")
        assert (r['revoked'],r['cancel_requested'],r['period_end'],r['renew'],r['generation'])==(1,1,0,0,1)
        assert a.scalar(d,"SELECT status FROM outbox WHERE event_key='privacy-fixture'")=='suppressed'
    assert call(raw,'tools/list').status_code==401
    assert post(c,'chat',message='plan my week').status_code==403


def test_profile_reset_retains_unrelated_goal_and_consent(env):
    c=login('client@example.test',env);setup(c,env);raw=extract(issue(c,env))
    with a.db(True) as d:
        u=dict(a.one(d,"SELECT * FROM users WHERE email='client@example.test'"));uid=u['id']
        other_goal=planner.make_plan(d,uid,'routine',14,30,date.today())
        revoke_companion(BookingStore(d,'sqlite'),uid,u,'reset')
        assert ob.profile(d,uid) is None
        assert a.scalar(d,'SELECT count(*) FROM companion_goals WHERE user_id=?',uid)==1
        assert a.scalar(d,'SELECT id FROM companion_goals WHERE user_id=?',uid)==other_goal
        assert a.scalar(d,'SELECT count(*) FROM companion_consents WHERE user_id=?',uid)==1
    assert call(raw,'tools/list').status_code==401
    assert post(c,'chat',message='plan').status_code==403


def test_withdraw_races_paid_intake(env):
    with a.db(True) as d:
        u=dict(a.one(d,"SELECT * FROM users WHERE email='client@example.test'"));uid=u['id']
        start=datetime.now(timezone.utc)+timedelta(days=100)
        sid=d.execute("INSERT INTO slots(starts,ends,kind) VALUES(?,?,'discovery')",(start.isoformat(),(start+timedelta(minutes=30)).isoformat())).lastrowid
        reserve_intake(BookingStore(d,'sqlite'),uid,sid,9900,'privacy-race')
    barrier=Barrier(2)
    def run(action):
        barrier.wait(timeout=5)
        with a.db(True) as d:
            store=BookingStore(d,'sqlite')
            if action=='withdraw':revoke_companion(store,uid,u,'withdraw')
            else:finalize_paid_intake(store,'privacy-race','pi_fixture',ob.VERSION)
    with ThreadPoolExecutor(2) as pool:list(pool.map(run,('withdraw','paid')))
    with a.db() as d:
        assert ob.profile(d,uid) is None
        assert a.scalar(d,"SELECT status FROM stripe_intake_orders WHERE id='privacy-race'")=='refund_due'
        assert a.scalar(d,"SELECT count(*) FROM appointments WHERE user_id=? AND status='booked'",uid)==0
