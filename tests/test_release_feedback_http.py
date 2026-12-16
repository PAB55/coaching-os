"""Authenticated feedback lifecycle and selected-goal regressions; synthetic fixtures only."""
import re
from datetime import timedelta

import pytest
import app as a
import engagement
import planner
from fastapi.testclient import TestClient
from test_workflows import env, login, token
from test_companion import setup, post as chat
from test_engagement import post as dev


def fields(c):
    page=c.get('/development')
    assert page.status_code==200
    return {'strategy':'deadline','token':re.search(r'name="token" value="([a-f0-9]{64})"',page.text).group(1)}


def checkin(c,available=5,blocker='time'):
    assert dev(c,'checkin',available=available,worked=0,status='planned',blocker=blocker).status_code==303


def test_feedback_http_validation_and_expiry(env):
    c=login('client@example.test',env);other=login('other@example.test',env);owner=login('owner@example.test',env)
    setup(c,env);checkin(c);original=fields(c)
    assert TestClient(a.app).post('/development/coaching_feedback',data=original).status_code==401
    assert c.post('/development/coaching_feedback',data={**original,'rating':'helpful','csrf':'bad'}).status_code==403
    assert dev(other,'coaching_feedback',**original,rating='helpful').status_code==403
    assert owner.post('/development/coaching_feedback',data={**original,'rating':'helpful','csrf':token(owner,'/development/admin')}).status_code==403
    assert dev(c,'coaching_feedback',**original,rating='invalid').status_code==400
    checkin(c,available=10)
    assert dev(c,'coaching_feedback',**original,rating='helpful').status_code==409
    current=fields(c)
    assert dev(c,'coaching_feedback',**current,rating='not_tried').status_code==303
    assert fields(c)==current
    assert dev(c,'coaching_feedback',**current,rating='helpful',tactic='alternative_v1').status_code==400
    assert dev(c,'coaching_feedback',**current,rating='not_tried',tactic='primary_v1').status_code==400
    assert dev(c,'coaching_feedback',**current,rating='helpful',tactic='primary_v1').status_code==303
    export=c.get('/portal/export').json()
    assert len(export['companion_coaching_feedback'])==1
    assert export['companion_coaching_feedback'][0]['rating']=='helpful'
    assert export['companion_coaching_feedback'][0]['tactic']=='primary_v1'
    assert 'token' not in export['companion_coaching_feedback'][0]
    assert not other.get('/portal/export').json()['companion_coaching_feedback']
    uid=export['profile']['id']
    with a.db(True) as db:
        db.execute('UPDATE companion_memberships SET period_end=0 WHERE user_id=?',(uid,))
    assert dev(c,'coaching_feedback',**current,rating='helpful').status_code==403
    assert dev(c,'feedback_delete',confirm='no').status_code==400
    assert dev(c,'feedback_delete',confirm='yes').status_code==303
    assert not c.get('/portal/export').json()['companion_coaching_feedback']


@pytest.mark.parametrize('mode',['withdraw','reset','revoke'])
def test_feedback_deleted_on_privacy_lifecycle(env,mode):
    c=login('client@example.test',env);owner=login('owner@example.test',env)
    setup(c,env);checkin(c)
    assert dev(c,'coaching_feedback',**fields(c),rating='not_helpful').status_code==303
    uid=c.get('/portal/export').json()['profile']['id']
    if mode=='withdraw':
        assert chat(c,'withdraw').status_code==303
    else:
        from test_onboarding import intake_post
        if mode=='reset':
            assert intake_post(c,'reset').status_code==303
        else:
            assert intake_post(owner,'revoke',user=uid).status_code==303
    assert not c.get('/portal/export').json()['companion_coaching_feedback']


def test_selected_goal_and_safety_take_precedence(env):
    c=login('client@example.test',env);setup(c,env);checkin(c)
    uid=c.get('/portal/export').json()['profile']['id'];day=engagement.today(a)
    with a.db(True) as db:
        gid=planner.make_plan(db,uid,'career',30,30,day)
        db.execute('UPDATE companion_steps SET due=? WHERE goal_id=?',((day+timedelta(days=29)).isoformat(),gid))
        selected=planner.lookup(db,uid,gid)
    reply=chat(c,'chat',message='Adapt my coaching plan',goal=gid)
    assert reply.status_code==200 and selected['steps'][0]['title'] in reply.text
    # The response itself, not the goal selector elsewhere on the page, must use the selected task.
    assert 'Next milestone: '+selected['title'] in reply.text
    crisis=chat(c,'chat',message='I want to die but adapt my coaching plan',goal=gid)
    assert crisis.status_code==200 and '988' in crisis.text
    assert 'Suggested work block:' not in crisis.text
    boundary=chat(c,'chat',message='Diagnose my depression and adapt my coaching plan',goal=gid)
    assert boundary.status_code==200 and 'Suggested work block:' not in boundary.text
