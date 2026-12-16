import hashlib,re
from fastapi.testclient import TestClient
from test_workflows import env,login,token
from test_companion import setup,post
import app as a
import client_connector as cc
import planner,service_control
from datetime import date

def issue(c,creds,platform='claude',agree='yes'):
    return c.post('/connectors/issue',data={'csrf':token(c,'/connectors'),'password':creds['client@example.test'],'agree':agree,'platform':platform},follow_redirects=False)
def extract(r):
    assert r.status_code==200,r.text
    return re.search(r'cos_demo_[A-Za-z0-9_-]{43}',r.text).group()
def call(raw,method='tools/call',params=None,**headers):
    return TestClient(a.app).post('/mcp',json={'jsonrpc':'2.0','id':1,'method':method,'params':params or {}},headers={'Authorization':'Bearer '+raw,**headers})

def test_connector_gate_rotation_and_scope(env):
    c=login('client@example.test',env);owner=login('owner@example.test',env)
    assert owner.get('/connectors').status_code==403
    assert issue(c,env).status_code==403
    setup(c,env);assert issue(c,env,agree='no').status_code==403
    first=extract(issue(c,env));second=extract(issue(c,env))
    assert first!=second and call(first,'tools/list').status_code==401
    assert second not in c.get('/connectors').text
    with a.db() as d:assert a.one(d,'SELECT digest FROM companion_connector_tokens')[0]==hashlib.sha256(second.encode()).hexdigest()
    assert call(second,'initialize').json()['result']['protocolVersion']==cc.VERSION
    assert len(call(second,'tools/list').json()['result']['tools'])==3
    assert call(second,params={'name':'get_my_plan'}).json()['result']['structuredContent']['goals']
    assert call(second,params={'name':'get_my_plan','arguments':{'user_id':2}}).json()['result']['isError']
    assert call(second,'tools/list',origin='https://evil.example').status_code==403
    assert c.post('/mcp',json={'jsonrpc':'2.0','id':1,'method':'tools/list'}).status_code==401

def test_connector_isolation_and_progress(env):
    c=login('client@example.test',env);setup(c,env);raw=extract(issue(c,env))
    with a.db(True) as d:
        uid=a.scalar(d,"SELECT id FROM users WHERE email='client@example.test'");other=a.scalar(d,"SELECT id FROM users WHERE email='other@example.test'")
        other_goal=planner.make_plan(d,other,'routine',14,30,date.today());gid=planner.goals(d,uid)[0]['id']
    assert call(raw,params={'name':'get_my_next_step','arguments':{'goal_id':other_goal}}).json()['result']['isError']
    assert not call(raw,params={'name':'get_my_next_step','arguments':{'goal_id':gid}}).json()['result']['isError']
    assert call(raw,params={'name':'compare_my_priorities','arguments':{'minutes':True}}).json()['result']['isError']
    assert post(c,'goal_step',goal=gid,ordinal=0,done=1).status_code==303
    goals=call(raw,params={'name':'get_my_plan'}).json()['result']['structuredContent']['goals'];assert len(goals)==1 and goals[0]['completed']==1

def test_connector_revocation_pause_and_expiry(env):
    c=login('client@example.test',env);setup(c,env);raw=extract(issue(c,env));other=extract(issue(c,env,'chatgpt'))
    assert c.post('/connectors/revoke',data={'csrf':token(c,'/connectors'),'platform':'claude'},follow_redirects=False).status_code==303
    assert call(raw,'tools/list').status_code==401 and call(other,'tools/list').status_code==200
    with a.db(True) as d:
        u=a.one(d,"SELECT * FROM users WHERE role='owner'");rev=service_control.state(d)[1];rev=service_control.change(a,d,u,'paused',rev)
    assert call(other,'tools/list').status_code==403
    with a.db(True) as d:service_control.change(a,d,u,'running',rev)
    assert call(other,'tools/list').status_code==403
    raw=extract(issue(c,env));other=extract(issue(c,env,'chatgpt'))
    with a.db(True) as d:d.execute("UPDATE companion_connector_tokens SET expires=0 WHERE platform='chatgpt'");d.execute('UPDATE companion_memberships SET period_end=0')
    assert call(other,'tools/list').status_code==401 and call(raw,'tools/list').status_code==403
    assert post(c,'withdraw').status_code==303
    with a.db() as d:assert a.scalar(d,'SELECT COUNT(*) FROM companion_connector_tokens')==0

def test_stdio_bridge(tmp_path):
    from tools.companion_stdio import read_token,forward
    import httpx,os,pytest
    p=tmp_path/'token';raw='cos_demo_'+'a'*43;p.write_text(raw);p.chmod(0o600)
    assert read_token(p)==raw
    def responder(r):
        assert r.url.host=='127.0.0.1' and r.headers['authorization']=='Bearer '+raw
        return httpx.Response(200,json={'jsonrpc':'2.0','id':1,'result':{}})
    with httpx.Client(transport=httpx.MockTransport(responder)) as h:assert forward(h,8000,raw,{'id':1})['id']==1
    if os.name=='posix':
        p.chmod(0o644)
        with pytest.raises(ValueError):read_token(p)
