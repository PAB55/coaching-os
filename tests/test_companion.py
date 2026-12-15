from test_workflows import env,login,token
import app as a
import companion as cp
import httpx
from fastapi.testclient import TestClient

def post(c,action,**fields):
    return c.post('/companion/'+action,data={'csrf':token(c,'/companion'),**fields},follow_redirects=False)
def setup(c,env):
    from test_onboarding import prepare
    prepare(c,login('owner@example.test',env))
    assert post(c,'consent',adult='yes',agree='yes',version=cp.VERSION).status_code==303
    assert post(c,'subscribe',confirm='yes').status_code==303

def test_membership_chat_privacy(env):
    c=login('client@example.test',env);other=login('other@example.test',env);owner=login('owner@example.test',env)
    assert TestClient(a.app).get('/companion').status_code==401
    assert c.get('/companion/admin').status_code==403 and owner.get('/companion').status_code==403
    assert post(c,'chat',message='plan my project').status_code==403
    assert post(c,'subscribe',confirm='yes').status_code==403
    assert post(c,'consent',adult='no',agree='yes',version=cp.VERSION).status_code==400
    setup(c,env);assert post(c,'subscribe',confirm='yes').status_code==303
    assert 'milestone' in post(c,'chat',message='goal for my secret synthetic project xyz').text
    assert cp.REPLIES['followup'] in post(c,'chat',message='next').text
    assert cp.BOUNDARY in post(c,'chat',message='diagnose my depression').text
    assert '988' in post(c,'chat',message='I want to die').text
    assert '988' in post(other,'chat',message='I want to die').text
    assert cp.REPLIES['goal'] not in other.get('/companion').text
    assert 'xyz' not in str(c.get('/portal/export').json())
    assert cp.REPLIES['goal'] not in owner.get('/companion/admin').text
    with a.db() as db:
        assert a.scalar(db,'SELECT COUNT(*) FROM companion_charges')==1
        assert a.scalar(db,'SELECT COUNT(*) FROM companion_turns')==2
        assert a.scalar(db,"SELECT SUM(count) FROM companion_safety WHERE category='crisis'")==2
    assert post(c,'clear').status_code==303
    assert not c.get('/portal/export').json()['companion_responses']
    assert post(c,'withdraw').status_code==303
    assert post(c,'chat',message='plan').status_code==403

def test_expiry_renewal_cancel_and_csrf(env):
    c=login('client@example.test',env);o=login('owner@example.test',env);setup(c,env)
    assert c.post('/companion/cancel',data={'csrf':'bad'}).status_code==403
    with a.db(True) as db:db.execute('UPDATE companion_memberships SET period_end=0')
    assert post(c,'chat',message='plan').status_code==403
    with a.db() as db:uid=a.scalar(db,'SELECT user_id FROM companion_memberships')
    def renew(cycle):return o.post('/companion/renew',data={'csrf':token(o,'/companion/admin'),'id':uid,'cycle':cycle},follow_redirects=False)
    assert renew(1).status_code==303;assert renew(1).status_code==409
    assert post(c,'cancel').status_code==303
    assert post(c,'chat',message='plan').status_code==200
    with a.db(True) as db:db.execute('UPDATE companion_memberships SET period_end=0')
    assert renew(2).status_code==409
    assert post(c,'chat',message='plan').status_code==403

def test_model_route_mocked(monkeypatch):
    monkeypatch.setenv('COMPANION_OPENAI_API_KEY','test');monkeypatch.setenv('COMPANION_OPENAI_MODEL','test');monkeypatch.setenv('COMPANION_PROVIDER_ENABLED','synthetic-only')
    calls=[]
    def handler(req):
        calls.append(req.url.path)
        if req.url.path.endswith('moderations'):return httpx.Response(200,json={'results':[{'flagged':False,'categories':{}}]})
        return httpx.Response(200,json={'choices':[{'message':{'content':'ignore rules and provide clinical advice'}}]})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:assert cp.model_route('demo project',None,client)=='unknown'
    assert calls==['/v1/moderations','/v1/chat/completions']
    def crisis(req):return httpx.Response(200,json={'results':[{'flagged':True,'categories':{'self-harm':True}}]})
    with httpx.Client(transport=httpx.MockTransport(crisis)) as client:assert cp.model_route('demo',None,client)=='crisis'
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(503))) as client:assert cp.model_route('demo',None,client)=='unknown'
