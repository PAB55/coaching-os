"""Subscription generation fencing and invoice rollback."""
import pytest
import app as a
import stripe_membership as sm
from booking_store import BookingStore,revoke_companion
from test_workflows import env


def fixture(c):
    u=dict(a.one(c,"SELECT * FROM users WHERE email='client@example.test'"))
    c.execute("INSERT INTO stripe_membership_orders(id,user_id,amount,created,expires,appointment_id,revision) VALUES('v36',?,2900,1,2,1,1)",(u['id'],))
    return u


def apply(store,gen,invoice='in_fixture'):
    return sm.apply_reconciliation(store,'v36',gen,'active','sub_fixture','cus_fixture',500,1,(invoice,100,500,1),200)


def test_superseded_snapshot_cannot_restore_access(env):
    with a.db(True) as c:
        u=fixture(c);s=BookingStore(c,'sqlite')
        _,first=sm.claim_reconciliation(s,'v36');_,second=sm.claim_reconciliation(s,'v36')
        assert apply(s,first)=='superseded'
        assert apply(s,second)=='active'
        _,pending=sm.claim_reconciliation(s,'v36')
        revoke_companion(s,u['id'],u,'withdraw')
        assert apply(s,pending,'in_stale')=='superseded'
        r=sm.order(c,'v36');assert (r['revoked'],r['period_end'],r['renew'])==(1,0,0)
        assert a.scalar(c,'SELECT count(*) FROM stripe_membership_invoices')==1
        _,fresh=sm.claim_reconciliation(s,'v36');assert apply(s,fresh)=='active'
        assert sm.order(c,'v36')['period_end']==0 and sm.order(c,'v36')['renew']==0


def test_invoice_mapping_and_atomic_rollback(env):
    with a.db(True) as c:
        fixture(c);s=BookingStore(c,'sqlite');_,gen=sm.claim_reconciliation(s,'v36')
    with pytest.raises(RuntimeError,match='rollback'):
        with a.db(True) as c:
            assert apply(BookingStore(c,'sqlite'),gen)=='active';raise RuntimeError('rollback')
    with a.db(True) as c:
        assert a.scalar(c,'SELECT count(*) FROM stripe_membership_invoices')==0
        assert sm.order(c,'v36')['verified']==0
        s=BookingStore(c,'sqlite');assert apply(s,gen)=='active'
        _,new=sm.claim_reconciliation(s,'v36')
    with pytest.raises(ValueError,match='Invoice mapping changed'):
        with a.db(True) as c:
            sm.apply_reconciliation(BookingStore(c,'sqlite'),'v36',new,'active','sub_fixture','cus_fixture',600,1,('in_fixture',100,600,1),201)
    with a.db() as c:
        assert sm.order(c,'v36')['verified']==0
        assert a.scalar(c,"SELECT period_end FROM stripe_membership_invoices WHERE id='in_fixture'")==500
