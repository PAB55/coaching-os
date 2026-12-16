"""Shared test checkout reservation excludes duplicate orders and revoked clients."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import pytest
from fastapi import HTTPException
import app as a
import stripe_membership as sm
from booking_store import BookingStore,revoke_companion
from test_workflows import env,login
from test_stripe_membership import ready


def test_checkout_reservation_race(env):
    client=login('client@example.test',env);owner=login('owner@example.test',env)
    uid=ready(client,owner)
    with a.db() as d:u=dict(a.one(d,'SELECT * FROM users WHERE id=?',uid))
    barrier=Barrier(2)
    def attempt(i):
        barrier.wait(timeout=5)
        try:
            with a.db(True) as d:sm.reserve_checkout(BookingStore(d,'sqlite'),u,f'fixture-{i}',True,str(sm.PRICE))
            return 200
        except HTTPException as exc:return exc.status_code
    with ThreadPoolExecutor(2) as pool:assert sorted(pool.map(attempt,(0,1)))==[200,409]
    with a.db(True) as d:
        assert a.scalar(d,'SELECT count(*) FROM stripe_membership_orders WHERE user_id=?',uid)==1
        store=BookingStore(d,'sqlite');revoke_companion(store,uid,u,'withdraw')
        with pytest.raises(HTTPException) as exc:sm.reserve_checkout(store,u,'after-withdrawal',True,str(sm.PRICE))
        assert exc.value.status_code==403
        assert a.scalar(d,'SELECT count(*) FROM stripe_membership_orders WHERE user_id=?',uid)==1
