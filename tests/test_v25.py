import re
import app as a
import service_control as sc
import intelligence as ai
import stripe_membership as sm
from test_workflows import env,login,token
from test_companion import setup,post
from test_intelligence import config
from test_onboarding import prepare


def control(owner,env,target,revision=None,**extra):
    if revision is None:
        with a.db() as db:revision=sc.state(db)[1]
    data={'csrf':token(owner,'/readiness'),'target':target,'revision':revision,'password':env['owner@example.test'],'confirm':'yes'}|extra
    return owner.post('/readiness/chat-control',data=data,follow_redirects=False)


def test_owner_emergency_pause_preserves_crisis_privacy_and_billing(env,monkeypatch):
    owner=login('owner@example.test',env);client=login('client@example.test',env);other=login('other@example.test',env)
    setup(client,env);prepare(other,owner);assert post(other,'consent',adult='yes',agree='yes',version='companion-demo-v1').status_code==303
    assert client.post('/readiness/chat-control',data={'csrf':token(client,'/companion'),'confirm':'yes','target':'paused','revision':'initial','password':env['client@example.test']}).status_code==403
    assert control(owner,env,'paused',password='wrong').status_code==403
    assert control(owner,env,'paused',csrf='wrong').status_code==403
    assert control(owner,env,'paused').status_code==303
    assert control(owner,env,'running',revision='initial').status_code==409
    assert 'temporarily paused' in client.get('/companion').text
    assert 'Send message' not in client.get('/companion').text
    assert post(client,'chat',message='Plan a project').status_code==503
    config(monkeypatch);calls=[];monkeypatch.setattr(ai,'generate',lambda *x:calls.append(x))
    assert post(client,'chat',message='Plan a project',generate='yes').status_code==503 and not calls
    assert '988' in post(client,'chat',message='I want to die').text
    assert post(other,'subscribe',confirm='yes').status_code==503
    assert client.get('/development').status_code==200
    assert post(client,'cancel').status_code==303
    assert post(client,'clear').status_code==303
    assert control(owner,env,'running').status_code==303
    assert post(client,'chat',message='Plan a project').status_code==200
    with a.db() as db:
        assert a.scalar(db,"SELECT COUNT(*) FROM audit WHERE action IN ('companion_chat_paused','companion_chat_running')")==2
        assert a.scalar(db,'SELECT COUNT(*) FROM companion_charges')==1


def test_pause_resume_discards_inflight_and_invalidates_old_thread(env,monkeypatch):
    config(monkeypatch);owner=login('owner@example.test',env);client=login('client@example.test',env);setup(client,env)
    monkeypatch.setattr(ai,'generate',lambda *x:('ok','A synthetic planning response.'))
    reply=post(client,'chat',message='First practical question',generate='yes',thread='yes')
    old=re.search(r'name="thread_token" value="([^"]+)"',reply.text).group(1)
    assert control(owner,env,'paused').status_code==303
    assert control(owner,env,'running').status_code==303
    assert post(client,'chat',message='Next',generate='yes',thread='yes',thread_token=old).status_code==409
    def in_flight(*args):
        with a.db(True) as db:
            u=a.one(db,"SELECT * FROM users WHERE role='owner'")
            sc.change(a,db,u,'paused',sc.state(db)[1]);sc.change(a,db,u,'running',sc.state(db)[1])
        return 'ok','INFLIGHT SHOULD NOT RENDER'
    monkeypatch.setattr(ai,'generate',in_flight)
    r=post(client,'chat',message='Another project question',generate='yes')
    assert r.status_code==409 and 'INFLIGHT SHOULD NOT RENDER' not in r.text


def test_pause_blocks_new_stripe_test_checkout_without_provider_call(env,monkeypatch):
    owner=login('owner@example.test',env);client=login('client@example.test',env)
    prepare(client,owner);assert post(client,'consent',adult='yes',agree='yes',version='companion-demo-v1').status_code==303
    monkeypatch.setenv('STRIPE_MEMBERSHIP_MODE','test-only');monkeypatch.setenv('STRIPE_TEST_SECRET_KEY','sk_test_mock')
    calls=[];monkeypatch.setattr(sm,'api',lambda *args,**kwargs:calls.append(args))
    assert control(owner,env,'paused').status_code==303
    r=client.post('/stripe-membership/start',data={'csrf':token(client,'/stripe-membership'),'confirm':'yes','amount':str(sm.PRICE)},follow_redirects=False)
    assert r.status_code==503 and not calls
    with a.db() as db:assert a.scalar(db,'SELECT COUNT(*) FROM stripe_membership_orders')==0


def test_provider_preflight_never_calls_without_explicit_test_mode(monkeypatch):
    import provider_preflight as pf
    calls=[]
    monkeypatch.setattr(sm,'api',lambda *args:calls.append(args))
    monkeypatch.setenv('STRIPE_MEMBERSHIP_MODE','test-only')
    monkeypatch.setenv('STRIPE_TEST_SECRET_KEY','sk_live_fake')
    assert not pf.configuration()['providers']['stripe-membership']['probe_configured']
    assert pf.probe('stripe-membership',True)['status']=='not_run'
    monkeypatch.setenv('STRIPE_TEST_SECRET_KEY','sk_test_privateplaceholder')
    assert pf.configuration()['providers']['stripe-membership']['probe_configured']
    assert pf.probe('stripe-membership')['status']=='not_run' and not calls
    monkeypatch.setenv('APP_ENV','production')
    assert pf.probe('stripe-membership',True)['status']=='not_run' and not calls


def test_provider_probe_results_are_narrow_and_redacted(monkeypatch):
    import json
    import provider_preflight as pf
    monkeypatch.setenv('APP_ENV','sandbox')
    monkeypatch.setenv('STRIPE_MEMBERSHIP_MODE','test-only')
    monkeypatch.setenv('STRIPE_TEST_SECRET_KEY','sk_test_privateplaceholder')
    seen=[]
    def api(*args):
        seen.append(args);return {'object':'balance','livemode':False,'available':[{'amount':123456789}]}
    monkeypatch.setattr(sm,'api',api)
    r=pf.probe('stripe-membership',True)
    assert r['status']=='test_read_verified' and seen==[('GET','balance')]
    assert '123456789' not in json.dumps(r) and 'privateplaceholder' not in json.dumps(pf.configuration())
    monkeypatch.setattr(sm,'api',lambda *args:{'object':'balance','livemode':True})
    assert pf.probe('stripe-membership',True)['status']=='provider_unverified'
    config(monkeypatch);monkeypatch.setattr(ai,'generate',lambda *args:('ok','Synthetic private answer never included'))
    assert pf.probe('ai',True)['status']=='synthetic_reply_returned'
    monkeypatch.setattr(ai,'generate',lambda *args:('boundary',None))
    assert pf.probe('ai',True)['status']=='synthetic_reply_not_verified'
    monkeypatch.setenv('EMAIL_TEST_MODE','resend-sink');monkeypatch.setenv('RESEND_TEST_KEY','re_testplaceholder')
    monkeypatch.setattr(pf.delivery,'send',lambda trial:'test-receipt-id')
    assert pf.probe('email',True)['status']=='test_sink_accepted'
    assert 'test-receipt-id' not in json.dumps(pf.probe('email',True))


def test_inflight_stripe_checkout_retained_not_redirected_after_pause(env,monkeypatch):
    owner=login('owner@example.test',env);client=login('client@example.test',env)
    prepare(client,owner);assert post(client,'consent',adult='yes',agree='yes',version='companion-demo-v1').status_code==303
    monkeypatch.setenv('STRIPE_MEMBERSHIP_MODE','test-only');monkeypatch.setenv('STRIPE_TEST_SECRET_KEY','sk_test_mock')
    def api(method,path,data,idem):
        assert (method,path)==('POST','checkout/sessions')
        with a.db(True) as db:
            u=a.one(db,"SELECT * FROM users WHERE role='owner'")
            sc.change(a,db,u,'paused',sc.state(db)[1]);sc.change(a,db,u,'running',sc.state(db)[1])
        return {'id':'cs_test_123abc','livemode':False,'mode':'subscription','client_reference_id':data['client_reference_id'],'currency':'usd','amount_total':sm.PRICE,'status':'open','url':'https://checkout.stripe.com/c/pay/cs_test_123abc'}
    monkeypatch.setattr(sm,'api',api)
    r=client.post('/stripe-membership/start',data={'csrf':token(client,'/stripe-membership'),'confirm':'yes','amount':str(sm.PRICE)},follow_redirects=False)
    assert r.status_code==303 and r.headers['location'].startswith('/stripe-membership?')
    with a.db() as db:
        assert a.one(db,'SELECT session_id FROM stripe_membership_orders')[0]=='cs_test_123abc'
