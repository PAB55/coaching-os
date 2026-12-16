"""Run the shared simulator service against the actual application database."""
import time
import pytest
from fastapi import HTTPException
import app as a
import companion as cp
import demo_membership as demo
import onboarding
from booking_store import BookingStore
from test_workflows import env, login, token
from test_companion import setup, post


def test_owner_renewal_rechecks_region(env):
    c=login('client@example.test',env);o=login('owner@example.test',env)
    setup(c,env)
    with a.db(True) as db:
        uid=a.scalar(db,'SELECT user_id FROM companion_memberships')
        db.execute('UPDATE companion_memberships SET period_end=0 WHERE user_id=?',(uid,))
        db.execute("UPDATE users SET region='CA' WHERE id=?",(uid,))
    response=o.post('/companion/renew',data={'csrf':token(o,'/companion/admin'),'id':uid,'cycle':1},follow_redirects=False)
    assert response.status_code==403
    with a.db() as db:
        assert a.scalar(db,'SELECT COUNT(*) FROM companion_charges')==1


def test_shared_membership_with_actual_sql_and_withdrawal(env):
    c=login('client@example.test',env);setup(c,env)
    with a.db(True) as db:
        uid=a.scalar(db,'SELECT user_id FROM companion_memberships')
        store=BookingStore(db,'sqlite')
        assert not demo.start(store,uid,int(time.time()),onboarding.VERSION,cp.VERSION)
        assert a.scalar(db,'SELECT COUNT(*) FROM companion_charges')==1
    assert post(c,'withdraw').status_code==303
    with a.db(True) as db:
        store=BookingStore(db,'sqlite')
        with pytest.raises(HTTPException) as exc:
            demo.start(store,uid,int(time.time())+demo.PERIOD,onboarding.VERSION,cp.VERSION)
        assert exc.value.status_code==403
        assert a.scalar(db,'SELECT COUNT(*) FROM companion_charges')==1
