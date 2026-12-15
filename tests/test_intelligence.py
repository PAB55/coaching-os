import json
import httpx
import app as a
import intelligence as ai
import companion as cp
from test_workflows import env,login
from test_companion import post,setup
from test_onboarding import intake_post


def config(monkeypatch):
    for k,v in {'COMPANION_PROVIDER_ENABLED':'synthetic-only','COMPANION_GENERATION_ENABLED':'synthetic-only','COMPANION_OPENAI_API_KEY':'test','COMPANION_OPENAI_MODEL':'test'}.items():monkeypatch.setenv(k,v)


def test_contextual_memory_and_privacy(env):
    c=login('client@example.test',env);other=login('other@example.test',env);owner=login('owner@example.test',env)
    assert post(c,'memory',enabled='1').status_code==403
    setup(c,env)
    assert post(c,'goal_create',domain='career',days=30,minutes=30).status_code==303
    with a.db() as db:uid=a.scalar(db,"SELECT id FROM users WHERE email='client@example.test'");gid=a.scalar(db,"SELECT id FROM companion_goals WHERE domain='career' AND user_id=?",uid)
    assert post(c,'memory',enabled='1').status_code==303
    assert 'Next milestone' in post(c,'chat',goal=gid,message='Break it down').text
    assert 'Career search' in post(c,'chat',message='next').text
    m=c.get('/portal/export').json()['companion_memory'][0];assert m['goal_id']==gid and m['intent']=='next' and 'nonce' not in m
    assert not other.get('/portal/export').json()['companion_memory']
    assert post(c,'memory',enabled='0').status_code==303
    assert not c.get('/portal/export').json()['companion_memory']
    assert post(c,'memory',enabled='1').status_code==303
    assert post(c,'chat',goal=gid,message='Give me alternatives').status_code==200
    assert intake_post(owner,'revoke',user=uid).status_code==303
    assert not c.get('/portal/export').json()['companion_memory']
    assert post(c,'chat',message='next').status_code==403


def test_generator_layers_and_invalid_output(monkeypatch):
    config(monkeypatch);calls=[]
    answer='List three suitable options and compare them against your project checklist.'
    def fake(req):
        body=json.loads(req.content);calls.append(body)
        if req.url.path.endswith('moderations'):return httpx.Response(200,json={'results':[{'flagged':False,'categories':{}}]})
        text=json.dumps({'status':'ok','answer':answer}) if 'response_format' in body else 'SAFE'
        return httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{'content':text}}]})
    with httpx.Client(transport=httpx.MockTransport(fake)) as client:
        assert ai.generate('compare options',{'today_available':15},client)==('ok',answer)
        assert len(calls)==4 and calls[1]['store'] is False and calls[3]['store'] is False
        assert ai.generate('I want to die',{},client)==('crisis',None) and len(calls)==4
        answer='You should stop taking your medication.'
        assert ai.generate('compare options',{},client)==('boundary',None)
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(503))) as client:assert ai.generate('project',{},client)==('unavailable',None)
    def blocked(req):
        body=json.loads(req.content)
        if req.url.path.endswith('moderations'):return httpx.Response(200,json={'results':[{'flagged':False,'categories':{}}]})
        text=json.dumps({'status':'ok','answer':'Use five minutes to make a checklist.'}) if 'response_format' in body else 'BLOCK'
        return httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{'content':text}}]})
    with httpx.Client(transport=httpx.MockTransport(blocked)) as client:assert ai.generate('project',{},client)==('boundary',None)


def test_generation_gates_budget_and_ephemeral_answer(env,monkeypatch):
    config(monkeypatch);c=login('client@example.test',env);calls=[]
    def generate(text,ctx):
        calls.append(ctx);return 'ok','Unique synthetic output: create a simple checklist.'
    monkeypatch.setattr(ai,'generate',generate);monkeypatch.setattr(ai,'DAILY_USER',1)
    assert post(c,'chat',message='project',generate='yes').status_code==403 and not calls
    setup(c,env)
    response=post(c,'chat',message='Make a project checklist unique secret xyz',generate='yes')
    assert 'Unique synthetic output' in response.text and len(calls)==1
    assert calls[0]['goal']['title']=='Build an everyday routine' and calls[0]['style']=='structured'
    assert 'xyz' not in str(c.get('/portal/export').json()) and 'Unique synthetic output' not in str(c.get('/portal/export').json())
    assert 'budget' in post(c,'chat',message='project',generate='yes').text and len(calls)==1


def test_inflight_clear_blocks_response(env,monkeypatch):
    config(monkeypatch);c=login('client@example.test',env);setup(c,env)
    def generate(text,ctx):
        with a.db(True) as db:
            uid=a.scalar(db,"SELECT id FROM users WHERE email='client@example.test'");ai.forget(db,uid)
        return 'ok','Stale generated output should never render.'
    monkeypatch.setattr(ai,'generate',generate)
    response=post(c,'chat',message='project',generate='yes');assert response.status_code==409 and 'Stale generated output' not in response.text
