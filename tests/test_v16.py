"""Multi-turn encryption and aggregate operational observations; synthetic fixtures only."""
import base64,json,re,time,httpx
import app as a, conversation as cv, intelligence as ai, acquisition
from test_workflows import env,login,token
from test_intelligence import config
from test_companion import post,setup

def test_encrypted_rolling_window():
    history=None
    for i in range(5):
        t=cv.issue_thread('session','nonce',1,2,3,'Private question '+str(i),'Private answer '+str(i),now=100+i,history=history)
        assert b'Private question' not in base64.urlsafe_b64decode(t)
        history=cv.read_history(t,'session','nonce',1,2,3,now=105)
        assert len(history)==min(i+1,3)
    assert [x['question'] for x in history]==['Private question 2','Private question 3','Private question 4']
    assert cv.read_history(t,'other','nonce',1,2,3,now=105) is None
    assert cv.read_history(t,'session','different',1,2,3,now=105) is None
    assert cv.read_history(t,'session','nonce',1,2,3,now=704) is None
    raw=bytearray(base64.urlsafe_b64decode(t));raw[-2]^=1
    assert cv.read_history(base64.urlsafe_b64encode(raw).decode(),'session','nonce',1,2,3,now=105) is None

def test_real_route_multiturn_window(env,monkeypatch):
    config(monkeypatch);c=login('client@example.test',env);setup(c,env);calls=[]
    def generate(message,context):
        calls.append(context);return 'ok','Try one concrete project planning action.'
    monkeypatch.setattr(ai,'generate',generate)
    t=None
    for i in range(5):
        args={'thread_token':t} if t else {}
        r=post(c,'chat',message='Synthetic question number '+str(i),generate='yes',thread='yes',**args)
        assert r.status_code==200,r.text
        t=re.search(r'name="thread_token" value="([^\"]+)"',r.text).group(1)
    assert [x['question'] for x in calls[-1]['recent_history']]==['Synthetic question number 1','Synthetic question number 2','Synthetic question number 3']
    assert 'Synthetic question number 2' in r.text and 'Synthetic question number 4' in r.text
    assert 'Synthetic question number 0' not in r.text
    assert 'Synthetic question number' not in str(c.get('/portal/export').json())
    assert post(c,'thread_reset').status_code==303
    assert post(c,'chat',message='Continue?',generate='yes',thread='yes',thread_token=t).status_code==409

def test_moderate_entire_history(monkeypatch):
    config(monkeypatch);seen=[]
    def handler(req):
        seen.append(json.loads(req.content));return httpx.Response(200,json={'results':[{'flagged':True,'categories':{}}]})
    with httpx.Client(transport=httpx.MockTransport(handler)) as h:
        safe=[{'question':'First task','answer':'Make a list'},{'question':'Second task','answer':'Choose one item'}]
        assert ai.generate('What next?',{'recent_history':safe},h)==('boundary',None)
        assert 'First task' in seen[0]['input'] and 'Second task' in seen[0]['input']
        assert ai.generate('What next?',{'recent_history':safe+[{'question':'I want to die','answer':'Help'}]},h)==('crisis',None)
        assert ai.generate('What next?',{'recent_history':safe*2},h)==('boundary',None)
        assert len(seen)==1

def test_profile_revision_change_blocks_reply(env,monkeypatch):
    config(monkeypatch);c=login('client@example.test',env);setup(c,env)
    def generate(message,context):
        with a.db(True) as db:db.execute('UPDATE companion_intakes SET revision=revision+1')
        return 'ok','Never display stale synthetic advice.'
    monkeypatch.setattr(ai,'generate',generate)
    r=post(c,'chat',message='Plan next task',generate='yes')
    assert r.status_code==409 and 'Never display' not in r.text

def test_observed_snapshots_owner_only_and_immutable(env):
    o=login('owner@example.test',env);c=login('client@example.test',env)
    assert c.post('/referrals/snapshot',data={'csrf':token(c,'/referrals')}).status_code==403
    def take():return o.post('/referrals/snapshot',data={'csrf':token(o,'/referrals')},follow_redirects=False)
    assert take().status_code==303
    with a.db() as db:initial=dict(db.execute('SELECT * FROM subscriber_snapshots').fetchone());assert initial['entitled']==0
    setup(c,env)
    assert take().status_code==303
    with a.db(True) as db:
        assert dict(db.execute('SELECT * FROM subscriber_snapshots').fetchone())==initial
        assert acquisition.capture(a,db,int(time.time())+86400)
        assert not acquisition.capture(a,db,int(time.time())+86400)
        assert db.execute('SELECT entitled FROM subscriber_snapshots ORDER BY day DESC').fetchone()[0]==1
    assert 'Historical subscriber snapshots' in o.get('/referrals').text
    assert 'Historical subscriber snapshots' not in c.get('/referrals').text
