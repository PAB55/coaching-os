from test_workflows import env,login
from test_companion import post,setup
import app as a
import planner
from datetime import date


def create(c,domain='career',days='14',minutes='30'):
    return post(c,'goal_create',domain=domain,days=days,minutes=minutes)


def test_contextual_goal_workflow(env):
    c=login('client@example.test',env);other=login('other@example.test',env);owner=login('owner@example.test',env)
    assert create(c).status_code==403
    setup(c,env);setup(other,env)
    assert create(c,days='7',minutes='15').status_code==400
    assert create(c).status_code==303
    g=c.get('/portal/export').json()['companion_goals'][0];gid=g['id']
    assert len(g['steps'])==6 and g['percent']==0
    assert 'Choose a target role' in post(c,'chat',goal=gid,message='What should I do today?').text
    assert post(c,'goal_step',goal=gid,ordinal=0,done=1).status_code==303
    reply=post(c,'chat',goal=gid,message='What next?').text
    assert 'Next: Update résumé' in reply and '1 of 6 milestones complete' in reply
    assert 'Next seven days' in post(c,'chat',goal=gid,message='plan my week').text
    assert post(c,'goal_blocker',goal=gid,blocker='resources').status_code==303
    assert 'List the missing materials' in post(c,'chat',goal=gid,message='I am stuck').text
    assert 'Remaining estimated work' in post(c,'chat',goal=gid,message='review progress').text
    assert post(c,'goal_step',goal=gid,ordinal=0,done=0).status_code==303
    assert c.get('/portal/export').json()['companion_goals'][0]['percent']==0
    assert post(other,'goal_step',goal=gid,ordinal=0,done=1).status_code==404
    assert post(other,'chat',goal=gid,message='next').status_code==404
    assert post(other,'goal_delete',goal=gid).status_code==404
    assert 'Career search' not in owner.get('/companion/admin').text
    assert all(x['domain']=='routine' for x in other.get('/portal/export').json()['companion_goals'])
    assert '988' in post(c,'chat',goal=gid,message='I want to die').text
    assert 'cannot assess or treat' in post(c,'chat',goal=gid,message='diagnose my depression').text
    assert post(c,'withdraw').status_code==303
    assert not c.get('/portal/export').json()['companion_goals']
    with a.db() as db:assert a.scalar(db,'SELECT COUNT(*) FROM companion_steps s JOIN companion_goals g ON g.id=s.goal_id WHERE g.user_id=?',c.get('/portal/export').json()['profile']['id'])==0


def test_catalog_feasibility():
    import sqlite3
    from pathlib import Path
    c=sqlite3.connect(':memory:');c.row_factory=sqlite3.Row
    c.executescript('CREATE TABLE users(id INTEGER PRIMARY KEY); INSERT INTO users VALUES(1);')
    c.executescript((Path(a.ROOT)/'companion.sql').read_text())
    for domain in planner.CATALOG:
        gid=planner.make_plan(c,1,domain,14,30,date(2026,12,15));g=planner.lookup(c,1,gid)
        assert all(s['due']<=g['due'] for s in g['steps'])
        assert [s['due'] for s in g['steps']]==sorted(s['due'] for s in g['steps'])


def test_standalone_digital_signup(env):
    from fastapi.testclient import TestClient
    from test_workflows import token
    c=TestClient(a.app); assert c.get('/digital').status_code==200
    def sign(**override):
        form={'email':'new-digital@example.test','password':'synthetic-unique-password','adult':'yes','demo':'yes','region':'NY','csrf':token(c,'/digital')};form.update(override)
        return c.post('/digital/signup',data=form,follow_redirects=False)
    assert sign(csrf='bad').status_code==403
    assert sign(email='real@example.com').status_code==400
    assert sign(adult='no').status_code==400
    r=sign();assert r.status_code==303 and r.headers['location']=='/companion'
    assert c.get('/companion').status_code==200
    assert create(c).status_code==403
    setup(c,env); assert create(c).status_code==303
    with a.db() as db:
        assert a.scalar(db,"SELECT COUNT(*) FROM purchases")==0
        assert a.scalar(db,"SELECT COUNT(*) FROM companion_charges")==1
    other=TestClient(a.app); assert other.get('/digital').status_code==200
    r=other.post('/digital/signup',data={'csrf':token(other,'/digital'),'email':'new-digital@example.test','password':'other-password-123','adult':'yes','demo':'yes','region':'NY'})
    assert r.status_code==409


def test_ai_routed_context_and_fail_closed(env,monkeypatch):
    import companion as cp
    c=login('client@example.test',env);setup(c,env);assert create(c).status_code==303
    gid=c.get('/portal/export').json()['companion_goals'][0]['id']
    monkeypatch.setattr(cp,'model_route',lambda *_:'progress_review')
    r=post(c,'chat',goal=gid,message='Could you recap where things stand?',synthetic_provider='yes')
    assert r.status_code==200 and 'Remaining estimated work' in r.text
    monkeypatch.setattr(cp,'model_route',lambda *_:'unknown')
    r=post(c,'chat',goal=gid,message='What next?',synthetic_provider='yes')
    assert cp.UNCERTAIN in r.text and 'Next: Choose a target role' not in r.text
    monkeypatch.setattr(cp,'model_route',lambda *_:'crisis')
    assert cp.CRISIS in post(c,'chat',goal=gid,message='ambiguous synthetic request',synthetic_provider='yes').text
