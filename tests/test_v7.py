import re
import app as a
import conversation
import intelligence as ai
from test_workflows import env,login,token
from test_companion import setup,post
from test_onboarding import intake_post,elapsed,DEFAULT
from test_intelligence import config


def test_friendly_followups_and_time_budget(env):
    c=login('client@example.test',env);setup(c,env)
    assert 'Hey!' in post(c,'chat',message='Hey').text
    assert 'No need to redo the whole plan' in post(c,'chat',message="I didn't finish it").text
    assert 'The reason I suggested' in post(c,'chat',message='Why that task?').text
    assert 'That gives us 5 minute(s)' in post(c,'chat',message='I only have 5 minutes today').text
    assert 'no available work time' in post(c,'chat',message='I only have 0 minutes').text
    assert 'two' in post(c,'chat',message="I'm not sure").text
    assert 'Absolutely.' in post(c,'chat',message='Can we try another approach?').text
    assert 'Nice work' in post(c,'chat',message='I did it').text
    assert c.get('/portal/export').json()['companion_goals'][0]['percent']==0
    assert 'cannot assess or treat' in post(c,'chat',message='Be my friend').text
    assert '988' in post(c,'chat',message='I want to die').text


def test_demo_onboarding_fee_atomic_refunds_and_export(env,monkeypatch):
    monkeypatch.setenv('ONBOARDING_DEMO_FEE_CENTS','9900')
    import onboarding as ob
    c=login('client@example.test',env);o=login('owner@example.test',env);other=login('other@example.test',env)
    with a.db() as db:slot=ob.available(a,db)[0]['id']
    assert '$99.00' in c.get('/onboarding').text
    assert intake_post(c,'book',slot=slot,agree='yes').status_code==409
    assert intake_post(c,'book',slot=slot,agree='yes',pay='yes',amount=1).status_code==409
    assert intake_post(c,'book',slot=slot,agree='yes',pay='yes',amount=9900).status_code==303
    assert intake_post(c,'book',slot=slot,agree='yes',pay='yes',amount=9900).status_code==409
    assert intake_post(other,'book',slot=slot,agree='yes',pay='yes',amount=9900).status_code==409
    p=c.get('/portal/export').json()['companion_intake_payments'];assert len(p)==1 and p[0]['amount']==9900 and p[0]['refunded'] is None
    assert not other.get('/portal/export').json()['companion_intake_payments']
    assert c.post('/action/cancel',data={'csrf':token(c,'/portal'),'id':p[0]['appointment_id']},follow_redirects=False).status_code==303
    assert c.get('/portal/export').json()['companion_intake_payments'][0]['refunded'] is not None
    assert intake_post(c,'book',slot=slot,agree='yes',pay='yes',amount=9900).status_code==303
    assert intake_post(c,'reset').status_code==303
    rows=c.get('/portal/export').json()['companion_intake_payments'];assert len(rows)==2 and all(r['refunded'] for r in rows)
    assert '$198.00' in o.get('/companion/admin').text
    with a.db() as db:assert a.scalar(db,'SELECT SUM(amount) FROM companion_intake_payments WHERE refunded IS NULL')==0


def test_thread_continuity_and_revocation(env,monkeypatch):
    config(monkeypatch);c=login('client@example.test',env);other=login('other@example.test',env);setup(c,env);setup(other,env)
    calls=[]
    def generate(text,ctx):
        calls.append(ctx);return 'ok','Try a short practical checklist for this task.'
    monkeypatch.setattr(ai,'generate',generate)
    def thread(r):return re.search(r'name="thread_token" value="([^"]+)"',r.text).group(1)
    first=post(c,'chat',message='Help me choose a synthetic project',generate='yes',thread='yes')
    t=thread(first);assert 'Help me choose a synthetic project' in first.text
    assert 'recent_exchange' not in calls[0]
    assert post(other,'chat',message='Why?',generate='yes',thread='yes',thread_token=t).status_code==409
    second=post(c,'chat',message='Why?',generate='yes',thread='yes',thread_token=t)
    assert second.status_code==200 and calls[-1]['recent_exchange']['question']=='Help me choose a synthetic project'
    assert 'synthetic project' not in str(c.get('/portal/export').json())
    assert post(c,'chat',message='Again?',generate='yes',thread='yes',thread_token=t).status_code==409
    t2=thread(second);assert post(c,'thread_reset').status_code==303
    assert post(c,'chat',message='Again?',generate='yes',thread='yes',thread_token=t2).status_code==409
    third=post(c,'chat',message='New synthetic project',generate='yes',thread='yes');t3=thread(third)
    assert post(c,'clear').status_code==303
    assert post(c,'chat',message='Again?',generate='yes',thread='yes',thread_token=t2).status_code==409
    assert post(c,'chat',message='Again?',generate='yes',thread='yes',thread_token=t3).status_code==409
    assert len(calls)==3


def test_thread_expiry_tamper_and_context_binding():
    t=conversation.issue_thread('session','nonce',1,3,4,'question','answer',now=10)
    assert conversation.read_thread(t,'session','nonce',1,3,4,now=20)=={'question':'question','answer':'answer'}
    assert conversation.read_thread(t,'session','nonce',1,3,4,now=610) is None
    assert conversation.read_thread(t+'x','session','nonce',1,3,4,now=20) is None
    assert conversation.read_thread(t,'session','nonce',2,3,4,now=20) is None
    assert conversation.read_thread(t,'session','nonce',1,3,5,now=20) is None
