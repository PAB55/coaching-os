"""Shared intake checkout hold and verified payment application regressions."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
import pytest
from fastapi import HTTPException
from test_workflows import env
import app as a
from booking_store import BookingStore, reserve_intake, finalize_paid_intake, book_demo_intake


def fixture(c):
    users = [a.one(c, 'SELECT id FROM users WHERE email=?', mail)['id'] for mail in ('client@example.test', 'other@example.test')]
    start = datetime.now(timezone.utc) + timedelta(days=60)
    slots = []
    for offset in (0, 30, 120):
        s = start + timedelta(minutes=offset)
        slots.append(c.execute("INSERT INTO slots(starts,ends,kind) VALUES(?,?,'discovery')", (s.isoformat(), (s+timedelta(hours=1)).isoformat())).lastrowid)
    return users, slots


@pytest.mark.parametrize('same_user,second_slot', [(False,1),(True,2)])
def test_competing_holds(env, same_user, second_slot):
    with a.db(True) as c: users,slots = fixture(c)
    barrier=Barrier(2)
    def attempt(i):
        barrier.wait(timeout=5)
        try:
            with a.db(True) as c:
                reserve_intake(BookingStore(c,'sqlite'),users[0 if same_user else i],slots[0 if i==0 else second_slot],9900,f'order-{i}')
            return 200
        except HTTPException as e:return e.status_code
    with ThreadPoolExecutor(2) as pool: assert sorted(pool.map(attempt,(0,1))) == [200,409]
    with a.db() as c: assert a.scalar(c,"SELECT COUNT(*) FROM stripe_intake_orders WHERE status='pending'")==1


def test_hold_blocks_demo_and_paid_replay_is_atomic(env):
    with a.db(True) as c:
        users,slots=fixture(c)
        reserve_intake(BookingStore(c,'sqlite'),users[0],slots[0],9900,'order-paid')
    with pytest.raises(HTTPException) as e:
        with a.db(True) as c: book_demo_intake(BookingStore(c,'sqlite'),users[1],slots[1],0,'fixture')
    assert e.value.status_code==409
    with pytest.raises(RuntimeError,match='rollback'):
        with a.db(True) as c:
            assert finalize_paid_intake(BookingStore(c,'sqlite'),'order-paid','pi_fixture','fixture')=='booked'
            raise RuntimeError('rollback')
    with a.db(True) as c:
        assert a.scalar(c,'SELECT COUNT(*) FROM appointments')==0
        assert a.scalar(c,'SELECT COUNT(*) FROM companion_intakes')==0
        assert a.scalar(c,"SELECT COUNT(*) FROM outbox WHERE kind='appointment'")==0
        assert a.one(c,"SELECT status FROM stripe_intake_orders WHERE id='order-paid'")['status']=='pending'
    barrier=Barrier(2)
    def paid(_):
        barrier.wait(timeout=5)
        with a.db(True) as c: return finalize_paid_intake(BookingStore(c,'sqlite'),'order-paid','pi_fixture','fixture')
    with ThreadPoolExecutor(2) as pool:assert list(pool.map(paid,(0,1)))==['booked','booked']
    with a.db() as c:
        assert a.scalar(c,'SELECT COUNT(*) FROM appointments')==1
        assert a.scalar(c,'SELECT COUNT(*) FROM companion_intakes')==1
        assert a.scalar(c,"SELECT COUNT(*) FROM outbox WHERE kind='appointment'")==1
        assert a.scalar(c,"SELECT COUNT(*) FROM audit WHERE action='stripe_test_intake_booked'")==1


@pytest.mark.parametrize('reason',['cancel','closed','elapsed'])
def test_paid_stale_hold_records_refund_obligation(env,reason):
    with a.db(True) as c:
        users,slots=fixture(c)
        store=BookingStore(c,'sqlite')
        reserve_intake(store,users[0],slots[0],9900,'order-stale')
        now=datetime.now(timezone.utc)
        if reason=='cancel':c.execute("UPDATE stripe_intake_orders SET cancel_requested=1 WHERE id='order-stale'")
        elif reason=='closed':c.execute('UPDATE slots SET closed=1 WHERE id=?',(slots[0],))
        else:now+=timedelta(days=61)
        assert finalize_paid_intake(store,'order-stale','pi_stale','fixture',now=now)=='refund_due'
        assert finalize_paid_intake(store,'order-stale','pi_stale','fixture',now=now)=='refund_due'
        assert a.scalar(c,'SELECT COUNT(*) FROM appointments')==0
        assert a.scalar(c,'SELECT COUNT(*) FROM companion_intakes')==0
        assert a.one(c,"SELECT payment_intent FROM stripe_intake_orders WHERE id='order-stale'")['payment_intent']=='pi_stale'
