"""Shared cancellation service regression and transaction races."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import pytest
from fastapi import HTTPException
from test_workflows import env
from test_v29 import setup
from booking_store import BookingStore, transition, mark_cancelled_refunds
import app as a


def test_cancel_releases_credit_and_rejects_cross_account(env):
    with a.db(True) as c:
        u,p,slots=setup(c); aid=a.book(c,slots[0],u=u,purchase=p)
        other=a.one(c,"SELECT * FROM users WHERE email='other@example.test'")
        with pytest.raises(HTTPException) as exc:transition(BookingStore(c,'sqlite'),aid,other,'cancel')
        assert exc.value.status_code==404
        with pytest.raises(HTTPException) as exc:transition(BookingStore(c,'sqlite'),aid,u,'complete')
        assert exc.value.status_code==403
        transition(BookingStore(c,'sqlite'),aid,u,'cancel')
        assert a.balance(c,p)==1
        with pytest.raises(HTTPException) as exc:transition(BookingStore(c,'sqlite'),aid,u,'cancel')
        assert exc.value.status_code==409
        assert a.book(c,slots[1],u=u,purchase=p)!=aid


def test_refund_atomicity_and_idempotence(env):
    with a.db(True) as c:
        u,p,slots=setup(c);aid=a.book(c,slots[0],u=u,purchase=p)
        c.execute('INSERT INTO companion_intake_payments(appointment_id,user_id,amount,created) VALUES(?,?,99,1)',(aid,u['id']))
        c.execute("INSERT INTO stripe_intake_orders(id,user_id,slot_id,appointment_id,amount,created,expires,status) VALUES('fixture-refund',?,?,?,99,1,2,'booked')",(u['id'],slots[0],aid))
    with pytest.raises(RuntimeError):
        with a.db(True) as c:
            transition(BookingStore(c,'sqlite'),aid,u,'cancel',now=10)
            raise RuntimeError('rollback')
    with a.db(True) as c:
        assert a.one(c,'SELECT status FROM appointments WHERE id=?',aid)[0]=='booked'
        assert a.one(c,'SELECT refunded FROM companion_intake_payments')[0] is None
        assert a.one(c,'SELECT status FROM stripe_intake_orders')[0]=='booked'
        store=BookingStore(c,'sqlite');transition(store,aid,u,'cancel',now=20)
        mark_cancelled_refunds(store,aid,now=30)
        assert a.one(c,'SELECT refunded FROM companion_intake_payments')[0]==20
        assert a.one(c,'SELECT status FROM stripe_intake_orders')[0]=='refund_due'


def test_cancel_complete_race(env):
    with a.db(True) as c:
        u,p,slots=setup(c);aid=a.book(c,slots[0],u=u,purchase=p)
        owner=dict(a.one(c,"SELECT * FROM users WHERE role='owner'"))
    barrier=Barrier(2)
    def attempt(action):
        barrier.wait(timeout=5)
        try:
            with a.db(True) as c:transition(BookingStore(c,'sqlite'),aid,owner,action)
            return 200
        except HTTPException as exc:return exc.status_code
    with ThreadPoolExecutor(2) as pool:assert sorted(pool.map(attempt,('cancel','complete')))==[200,409]
    with a.db() as c:
        status=a.one(c,'SELECT status FROM appointments WHERE id=?',aid)[0]
        assert status in ('cancelled','completed')
        assert a.balance(c,p)==int(status=='cancelled')
