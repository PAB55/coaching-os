"""Full-app feedback boundary regressions; synthetic fixtures only."""
import pytest
import app as a
from test_workflows import env, login, token
from test_companion import setup
from test_engagement import post as dev
from test_release_feedback_http import fields, checkin


def test_two_eligible_clients_replay_and_scoped_delete(env):
    first=login('client@example.test',env)
    second=login('other@example.test',env)
    setup(first,env);setup(second,env)
    checkin(first);checkin(second)
    own,other=fields(first),fields(second)
    assert own['token']!=other['token']
    assert dev(second,'coaching_feedback',**own,rating='helpful').status_code==409
    assert not second.get('/portal/export').json()['companion_coaching_feedback']
    assert dev(first,'coaching_feedback',**own,rating='helpful').status_code==303
    assert dev(second,'coaching_feedback',**other,rating='not_helpful').status_code==303
    uid=first.get('/portal/export').json()['profile']['id']
    with a.db(True) as db:
        db.execute('UPDATE companion_memberships SET period_end=0 WHERE user_id=?',(uid,))
    assert dev(first,'coaching_feedback',**own,rating='helpful').status_code==403
    assert dev(first,'feedback_delete',confirm='yes').status_code==303
    assert dev(first,'feedback_delete',confirm='yes').status_code==303
    assert not first.get('/portal/export').json()['companion_coaching_feedback']
    rows=second.get('/portal/export').json()['companion_coaching_feedback']
    assert len(rows)==1 and rows[0]['rating']=='not_helpful'


def test_feedback_stale_strategy_and_zero_availability(env):
    c=login('client@example.test',env);setup(c,env);checkin(c)
    old=fields(c)
    assert dev(c,'coaching_feedback',**{**old,'strategy':'fit'},rating='helpful').status_code==409
    checkin(c,available=0)
    assert dev(c,'coaching_feedback',**old,rating='helpful').status_code==409
    assert 'name="token"' not in c.get('/development').text
    assert not c.get('/portal/export').json()['companion_coaching_feedback']


@pytest.mark.parametrize('headers,body,expected',[
    ({'origin':'https://outside.example.test','content-type':'application/x-www-form-urlencoded'},'rating=helpful',403),
    ({'content-type':'application/json'},'{}',415),
    ({'content-type':'application/x-www-form-urlencoded'},'x='+'a'*8192,413),
    ({'content-type':'application/x-www-form-urlencoded'},'&'.join(f'x{i}=1' for i in range(13)),400),
    ({'content-type':'application/x-www-form-urlencoded'},b'\xff',400),
])
def test_malformed_feedback_request(env,headers,body,expected):
    c=login('client@example.test',env);setup(c,env);checkin(c)
    result=c.post('/development/coaching_feedback',content=body,headers=headers,follow_redirects=False)
    assert result.status_code==expected
    assert not c.get('/portal/export').json()['companion_coaching_feedback']


@pytest.mark.parametrize('csrf',['bad','é','x'*513])
def test_invalid_feedback_csrf(env,csrf):
    c=login('client@example.test',env);setup(c,env);checkin(c)
    result=c.post('/development/coaching_feedback',data={**fields(c),'rating':'helpful','csrf':csrf},follow_redirects=False)
    assert result.status_code==403
    assert not c.get('/portal/export').json()['companion_coaching_feedback']
