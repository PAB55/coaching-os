import re,time,hashlib
from datetime import datetime,timezone,timedelta
import httpx
from fastapi.testclient import TestClient
from test_workflows import env,login,token,post
import app as a,security,delivery,stripe_membership as sm
from test_onboarding import book,prepare
from test_companion import post as cp
from test_stripe_membership import config,ready,begin,oid,act

def action(c,path,base,**fields):return c.post(path,data={'csrf':token(c,base),**fields},follow_redirects=False)

def test_mfa_enroll_login_recovery_and_revocation(env):
    c=login('owner@example.test',env);other_session=login('owner@example.test',env);pw=env['owner@example.test'];fresh=TestClient(a.app)
    def sec(act,**f):return action(c,'/security/'+act,'/security',password=pw,**f)
    assert sec('start').status_code==303
    with a.db() as db:r=a.one(db,'SELECT * FROM mfa');key=r['secret']
    code=security.otp(key,int(time.time())//30)
    assert sec('enable',code='invalid').status_code==401
    r=sec('enable',code=code);assert r.status_code==200
    codes=re.findall(r'<code>([0-9A-F]{24})</code>',r.text);assert len(codes)==8
    assert other_session.get('/security').status_code==401
    def sign(code=''):return post(fresh,'login','/login',email='owner@example.test',password=pw,code=code)
    assert sign().status_code==401
    assert sign(code).status_code==401 # already used in enrollment
    assert sign(codes[0]).status_code==303
    another=TestClient(a.app);assert post(another,'login','/login',email='owner@example.test',password=pw,code=codes[0]).status_code==401
    assert sec('revoke',code=codes[1]).status_code==303
    assert fresh.get('/security').status_code==401
    assert post(fresh,'login','/login',email='owner@example.test',password=pw,code=codes[2]).status_code==303
    assert action(fresh,'/security/disable','/security',password=pw,code=codes[3]).status_code==303
    assert sign().status_code==303
    with a.db() as db:assert a.scalar(db,'SELECT COUNT(*) FROM mfa_recovery')==0

def test_mfa_rfc_vector():
    import base64
    # RFC 6238 SHA1 59s eight-digit result 94287082; six-digit suffix.
    assert security.otp(base64.b32encode(b'12345678901234567890').decode(),1)=='287082'

def test_billing_portal_identity_and_host(env,monkeypatch):
    fake=config(monkeypatch);monkeypatch.setenv('STRIPE_TEST_PORTAL_CONFIGURATION','bpc_demo')
    c=login('client@example.test',env);o=login('owner@example.test',env);other=login('other@example.test',env)
    ready(c,o);assert begin(c).status_code==303;k=oid(c);fake.paid(k);assert act(c,'refresh',order=k).status_code==303
    def provider(method,path,data=None,idem=None):
        if path=='billing_portal/sessions':
            assert data['customer']=='cus_'+k and data['configuration']=='bpc_demo'
            return {'livemode':False,'customer':data['customer'],'configuration':'bpc_demo','url':'https://billing.stripe.com/p/session?secret=test_demo'}
        return fake(method,path,data,idem)
    monkeypatch.setattr(sm,'api',provider)
    assert act(other,'portal',order=k).status_code==404
    assert act(o,'portal',order=k).status_code==403
    r=act(c,'portal',order='ignored');assert r.headers['location']=='https://billing.stripe.com/p/session?secret=test_demo'
    monkeypatch.setattr(sm,'api',lambda *args,**kwargs:{'livemode':False,'customer':'cus_'+k,'configuration':'bpc_demo','url':'https://evil.example/p/session?secret=test_demo'})
    assert act(c,'portal').headers['location'].startswith('/stripe-membership')

def test_email_sink_retry_and_revocation(env,monkeypatch):
    monkeypatch.setenv('EMAIL_TEST_MODE','resend-sink');monkeypatch.setenv('RESEND_TEST_KEY','re_mock');c=login('client@example.test',env);o=login('owner@example.test',env);slot=book(c)
    with a.db(True) as db:
        aid=a.one(db,'SELECT appointment_id FROM companion_intakes')[0];a.job(db,'client@example.test','appointment_reminder','DO NOT TRANSMIT',f'reminder:{aid}');db.execute("UPDATE outbox SET status='simulated' WHERE event_key=?",(f'reminder:{aid}',));oid_=a.one(db,'SELECT id FROM outbox WHERE event_key=?',f'reminder:{aid}')[0]
    attempts=[]
    def sender(tid):
        attempts.append(tid)
        if len(attempts)==1:raise httpx.ConnectError('mock')
        return 'synthetic-id'
    monkeypatch.setattr(delivery,'send',sender)
    assert action(o,'/delivery/send','/delivery',id=oid_,confirm='yes').status_code==303
    assert action(o,'/delivery/send','/delivery',id=oid_,confirm='yes').status_code==303
    assert attempts[0]==attempts[1]
    assert action(o,'/delivery/send','/delivery',id=oid_,confirm='yes').status_code==409
    assert c.get('/delivery').status_code==403
    with a.db(True) as db:db.execute("UPDATE appointments SET status='cancelled' WHERE id=?",(aid,))
    assert action(o,'/delivery/send','/delivery',id=oid_,confirm='yes').status_code==409

def test_email_sink_transport_has_no_client_data(monkeypatch):
    monkeypatch.setenv('EMAIL_TEST_MODE','resend-sink');monkeypatch.setenv('RESEND_TEST_KEY','re_mock')
    class Client:
        def __init__(self,**kw):assert kw['follow_redirects'] is False
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def post(self,url,headers,json):
            assert url=='https://api.resend.com/emails' and json['to']==['delivered@resend.dev'] and 'client' not in json['text'].replace('client data','')
            assert headers['Idempotency-Key']=='coaching-test-demo'
            return httpx.Response(200,json={'id':'synthetic-id'},request=httpx.Request('POST',url))
    monkeypatch.setattr(delivery.httpx,'Client',Client);assert delivery.send('demo')=='synthetic-id'

def test_video_link_private_and_windowed(env):
    c=login('client@example.test',env);o=login('owner@example.test',env);other=login('other@example.test',env);slot=book(c)
    with a.db() as db:aid=a.one(db,'SELECT appointment_id FROM companion_intakes')[0]
    url='https://meet.google.com/abc-defg-hij'
    def op(action_,who=o,**f):return action(who,'/meetings/'+action_,'/meetings',id=aid,**f)
    assert op('set',url='https://evil.example',confirm='yes').status_code==400
    assert op('set',who=c,url=url,confirm='yes').status_code==403
    assert op('set',url=url,confirm='yes').status_code==303
    assert url not in c.get('/meetings').text and url not in other.get('/meetings').text
    assert op('join',who=c,confirm='yes').status_code==403
    with a.db(True) as db:
        now=datetime.now(timezone.utc);db.execute('UPDATE slots SET starts=?,ends=? WHERE id=?',((now-timedelta(minutes=5)).isoformat(),(now+timedelta(minutes=25)).isoformat(),slot))
    assert op('join',who=other,confirm='yes').status_code==404
    assert op('join',who=c,confirm='yes').headers['location']==url
    assert op('remove').status_code==303
    assert op('join',who=c,confirm='yes').status_code==403

def test_referral_opt_in_revoke_and_cohorts(env):
    c=login('client@example.test',env);o=login('owner@example.test',env)
    assert action(c,'/referrals/create','/referrals',agree='yes').status_code==303
    code=re.search(r'/digital\?ref=([0-9a-f]{32})',c.get('/referrals').text)[1]
    def signup(n,agree='yes'):
        p=TestClient(a.app);return action(p,'/digital/signup','/digital?ref='+code,email=f'new{n}@example.test',password='long-synthetic-password',adult='yes',region='NY',demo='yes',ref=code,ref_agree=agree)
    assert signup(1).status_code==303;assert signup(2,'no').status_code==303
    assert action(c,'/referrals/revoke','/referrals').status_code==303;assert signup(3).status_code==303
    with a.db() as db:assert a.scalar(db,'SELECT COUNT(*) FROM referrals')==1
    page=o.get('/referrals');assert page.status_code==200 and 'Currently entitled' in page.text and 'new1@example.test' not in page.text
    assert action(o,'/referrals/create','/referrals',agree='yes').status_code==403

def test_voice_controls_are_gated(env):
    c=login('client@example.test',env);o=login('owner@example.test',env)
    assert 'id="voice-dictate"' not in c.get('/companion').text
    prepare(c,o)
    import companion
    assert cp(c,'consent',adult='yes',agree='yes',version=companion.VERSION).status_code==303
    assert cp(c,'subscribe',confirm='yes').status_code==303
    page=c.get('/companion');assert 'id="voice-dictate" disabled' in page.text and 'does not record audio or automatically send a transcript' in page.text and 'review and edit your draft before sending' in page.text
    assert c.get('/static/voice.js').status_code==200

def test_media_upload_release_and_access(env):
    c=login('client@example.test',env);o=login('owner@example.test',env);other=login('other@example.test',env)
    from test_engagement import post as dev
    data=b'%PDF-1.7\nSynthetic fixture only\n%%EOF'
    def upload(who,body=data,mime='application/pdf',**more):
        headers={'Content-Type':mime,'X-CSRF':token(who,'/library'),'X-Course':'weekly-v1','X-Title':'Synthetic%20worksheet','X-Reviewed':'yes',**more}
        return who.post('/library/upload',content=body,headers=headers)
    assert upload(c).status_code==403
    assert upload(o,b'<html>bad</html>').status_code==400
    assert upload(o,**{'X-Reviewed':'no'}).status_code==403
    r=upload(o);assert r.status_code==201;k=r.json()['id'];url='/library/file/'+k
    assert upload(o).status_code==409
    assert upload(o,b'%PDF-'+b'x'*(8*1024*1024)).status_code==413
    assert o.get(url).content==data and c.get(url).status_code==404
    assert action(o,'/library/toggle','/library',id=k,enabled=1,reviewed='yes').status_code==303
    prepare(c,o);import companion
    assert cp(c,'consent',adult='yes',agree='yes',version=companion.VERSION).status_code==303
    assert cp(c,'subscribe',confirm='yes').status_code==303
    assert dev(o,'publish',course='weekly-v1',enabled=1,reviewed='yes').status_code==303
    assert c.get(url).status_code==404
    assert dev(c,'enroll',course='weekly-v1').status_code==303
    r=c.get(url);assert r.content==data and r.headers['content-disposition'].startswith('attachment;') and r.headers['cache-control']=='no-store'
    assert other.get(url).status_code==404
    assert action(o,'/library/toggle','/library',id=k,enabled=0).status_code==303
    assert c.get(url).status_code==404
    assert action(o,'/library/toggle','/library',id=k,enabled=1,reviewed='yes').status_code==303
    assert dev(o,'publish',course='weekly-v1',enabled=0).status_code==303
    assert c.get(url).status_code==404

def test_worker_no_cache_or_private_offline_data(env):
    p=TestClient(a.app);r=p.get('/worker.js');assert r.status_code==200 and r.headers['service-worker-allowed']=='/' and r.headers['cache-control']=='no-store'
    assert 'caches.' not in r.text and "cache:'no-store'" in r.text and 'Connection required' in r.text and 'GET' in r.text
    assert '/static/install.js' in p.get('/').text
    assert "navigator.serviceWorker.register('/worker.js'" in p.get('/static/install.js').text
