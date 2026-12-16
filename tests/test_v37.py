"""Cancellation generation and late checkout mapping boundaries."""
import pytest
from fastapi import HTTPException
import app as a
import stripe_membership as sm
from booking_store import BookingStore
from test_workflows import env
from test_v36 import fixture


def test_cancel_fences_snapshot_and_binds_late_checkout(env):
    with a.db(True) as d:
        u=fixture(d);s=BookingStore(d,'sqlite');other=dict(a.one(d,"SELECT * FROM users WHERE email='other@example.test'"))
        _,gen=sm.claim_reconciliation(s,'v36')
        with pytest.raises(HTTPException) as e:sm.request_cancel(s,'v36',other)
        assert e.value.status_code==404
        sm.request_cancel(s,'v36',u);sm.request_cancel(s,'v36',u)
        assert sm.order(d,'v36')['generation']==gen+1
        assert sm.apply_reconciliation(s,'v36',gen,'active','sub_fixture','cus_fixture',500,1,None,200)=='superseded'
        obj=dict(id='cs_test_fixture',livemode=False,mode='subscription',client_reference_id='v36',currency='usd',amount_total=sm.PRICE)
        sm.bind_session(s,'v36',obj);sm.bind_session(s,'v36',obj)
        with pytest.raises(ValueError):sm.bind_session(s,'v36',obj|{'id':'cs_test_different'})
        r=sm.order(d,'v36');assert r['session_id']=='cs_test_fixture' and r['cancel_requested']==1 and r['renew']==0
