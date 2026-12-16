"""Explicit conversational time budgets and verified membership evidence."""
import time
import pytest
import app as a
import companion as cp
import conversation
import stripe_membership as sm
from booking_store import BookingStore
from test_workflows import env,login
from test_companion import setup,post
from test_stripe_membership import config,ready,begin,oid,act,access


@pytest.mark.parametrize('message,minutes',[('I can spare 5 minutes. What should I do first?',5),('I’ve got 1 min right now; what can I do?',1),('I can spend 0 minutes today',0),('I have about 15 minutes for this, how should I use that time?',15)])
def test_explicit_time(message,minutes):
    assert conversation.intent(message)=='time'
    assert conversation.explicit_minutes(message)==minutes


def test_compound_time_request_and_scope(env):
    c=login('client@example.test',env);setup(c,env)
    r=post(c,'chat',message='I can spare 1 minute. What should I do first?')
    assert r.status_code==200 and 'That gives us 1 minute(s)' in r.text and 'one small preparation step' in r.text
    assert 'no available work time' in post(c,'chat',message='I can spend 0 minutes today').text
    assert conversation.intent('My project has 5 tasks due tomorrow') is None
    assert cp.classify('I can spare 5 minutes but I want to die')=='crisis'
    assert 'cannot assess or treat' in post(c,'chat',message='I can spare 5 minutes. Diagnose my depression.').text
    data=c.get('/portal/export').json()
    assert 'I can spare 1 minute' not in str(data)
    assert data['companion_goals'][0]['percent']==0


def test_entitlement_requires_matching_fresh_invoice_and_consent(env,monkeypatch):
    billing=config(monkeypatch);c=login('client@example.test',env);o=login('owner@example.test',env)
    uid=ready(c,o);assert begin(c).status_code==303;k=oid(c);sid,iid,ch=billing.paid(k)
    assert act(c,'refresh',order=k).status_code==303 and access(c)==200
    with a.db(True) as d:
        store=BookingStore(d,'sqlite');now=int(time.time())
        assert sm.entitlement_shared(store,uid,now)
        d.execute("INSERT INTO stripe_membership_orders(id,user_id,amount,created,expires,appointment_id,revision,status) SELECT 'terminal-fixture',user_id,amount,created,expires,appointment_id,revision,'expired' FROM stripe_membership_orders WHERE id=?",(k,))
        assert sm.owned(d,uid)['id']==k
        d.execute('UPDATE stripe_membership_invoices SET valid=0 WHERE id=?',(iid,))
        assert sm.entitlement_shared(store,uid,now) is None
        d.execute('UPDATE stripe_membership_invoices SET valid=1 WHERE id=?',(iid,))
        d.execute('UPDATE stripe_membership_orders SET verified=? WHERE id=?',(now+60,k))
        assert sm.entitlement_shared(store,uid,now) is None
        d.execute('UPDATE stripe_membership_orders SET verified=(SELECT verified FROM stripe_membership_invoices WHERE id=?) WHERE id=?',(iid,k))
        assert sm.entitlement_shared(store,uid,now)
        d.execute('DELETE FROM companion_consents WHERE user_id=?',(uid,))
        assert sm.entitlement_shared(store,uid,now) is None
    assert access(c)==403
