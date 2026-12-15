import app as a
import stripe_intake as si
import onboarding as ob
from test_workflows import env,login,token,post as apppost
from test_onboarding import intake_post,elapsed,DEFAULT
from test_companion import post
import companion as cp
import httpx

class FakeStripe:
    def __init__(self):self.sessions={};self.calls=[];self.fail=False;self.refund_status='succeeded'
    def __call__(self,method,path,data=None,idem=None):
        self.calls.append((method,path,idem))
        if self.fail:raise httpx.ConnectError('test outage')
        if path=='checkout/sessions':
            oid=data['client_reference_id'];sid='cs_test_'+oid
            assert data['mode']=='payment' and data['payment_method_types[0]']=='card' and idem=='intake-create-'+oid
            return self.sessions.setdefault(sid,{'id':sid,'livemode':False,'client_reference_id':oid,'mode':'payment','currency':'usd','amount_total':int(data['line_items[0][price_data][unit_amount]']),'status':'open','payment_status':'unpaid','url':'https://checkout.stripe.com/c/pay/'+sid}) .copy()
        if path.endswith('/expire'):
            s=self.sessions[path.split('/')[2]];s['status']='expired';return s.copy()
        if path.startswith('checkout/sessions/'):return self.sessions[path.split('/')[-1]].copy()
        if path=='refunds':return {'id':'re_test1','livemode':False,'payment_intent':data['payment_intent'],'amount':int(data['amount']),'status':self.refund_status}
        if path=='refunds/re_test1':return {'id':'re_test1','livemode':False,'payment_intent':'pi_test1','amount':9900,'status':self.refund_status}
        raise AssertionError(path)
    def paid(self,oid):self.sessions['cs_test_'+oid].update(status='complete',payment_status='paid',payment_intent='pi_test1')

def config(monkeypatch):
    monkeypatch.setenv('STRIPE_INTAKE_MODE','test-only');monkeypatch.setenv('STRIPE_TEST_SECRET_KEY','sk_test_mock');monkeypatch.setenv('ONBOARDING_DEMO_FEE_CENTS','9900');fake=FakeStripe();monkeypatch.setattr(si,'api',fake);return fake

def act(c,action,**f):return c.post('/stripe-intake/'+action,data={'csrf':token(c,'/onboarding' if action=='start' else '/stripe-intake'),**f},follow_redirects=False)
def start(c,slot):return act(c,'start',slot=slot,agree='yes',pay='yes',amount=9900)
def first_slot():
    with a.db() as c:return ob.available(a,c)[0]['id']
def getorder():
    with a.db() as c:return dict(a.one(c,'SELECT * FROM stripe_intake_orders ORDER BY created DESC LIMIT 1'))

def test_test_checkout_payment_onboarding_refund(env,monkeypatch):
    fake=config(monkeypatch);c=login('client@example.test',env);other=login('other@example.test',env);o=login('owner@example.test',env);slot=first_slot()
    assert intake_post(c,'book',slot=slot,agree='yes',pay='yes',amount=9900).status_code==409
    r=start(c,slot);assert r.status_code==303 and r.headers['location'].startswith('https://checkout.stripe.com/');row=getorder();oid=row['id']
    assert not c.get('/portal/export').json()['companion_intake'];assert start(other,slot).status_code==409
    assert act(other,'refresh',order=oid).status_code==404
    assert c.get('/stripe-intake').status_code==200 and getorder()['status']=='pending'
    assert act(c,'refresh',order=oid).status_code==303 and getorder()['status']=='pending'
    fake.paid(oid);assert act(c,'refresh',order=oid).status_code==303;row=getorder();assert row['status']=='booked'
    assert act(o,'refresh',order=oid).status_code==303
    with a.db() as db:assert a.scalar(db,'SELECT COUNT(*) FROM appointments')==1 and a.scalar(db,'SELECT COUNT(*) FROM companion_intake_payments')==0
    assert not other.get('/portal/export').json()['stripe_test_intake_orders'];assert c.get('/portal/export').json()['stripe_test_intake_orders'][0]['status']=='booked'
    assert post(c,'consent',adult='yes',agree='yes',version=cp.VERSION).status_code==303
    assert post(c,'subscribe',confirm='yes').status_code==403
    assert apppost(c,'cancel','/portal',id=row['appointment_id']).status_code==303;assert getorder()['status']=='refund_due'
    fake.refund_status='pending';assert act(o,'refresh',order=oid).status_code==303;assert getorder()['status']=='refund_due'
    fake.refund_status='succeeded';assert act(c,'refresh',order=oid).status_code==303;assert getorder()['status']=='refunded'
    assert act(c,'refresh',order=oid).status_code==303;assert sum(p=='refunds' for _,p,_ in fake.calls)==1

def test_checkout_outage_mismatch_expiry_and_withdrawal(env,monkeypatch):
    fake=config(monkeypatch);c=login('client@example.test',env);other=login('other@example.test',env);slot=first_slot();fake.fail=True
    assert start(c,slot).status_code==303;row=getorder();oid=row['id'];assert row['status']=='pending' and not row['session_id'];assert start(other,slot).status_code==409
    fake.fail=False;assert act(c,'retry',order=oid).headers['location'].startswith('https://checkout.stripe.com/');sid=getorder()['session_id']
    fake.paid(oid);fake.sessions[sid]['amount_total']=1
    assert act(c,'refresh',order=oid).status_code==303 and getorder()['status']=='pending'
    fake.sessions[sid]['amount_total']=9900
    assert post(c,'withdraw').status_code==303;assert getorder()['cancel_requested']==1
    assert act(c,'refresh',order=oid).status_code==303 and getorder()['status']=='refund_due';assert not c.get('/portal/export').json()['companion_intake']
    assert act(c,'refresh',order=oid).status_code==303 and getorder()['status']=='refunded'
    assert start(other,slot).status_code==303;oid2=getorder()['id']
    # Verify explicit cancel via provider expiry, not local timer.
    with a.db() as db:oid2=a.one(db,"SELECT id FROM stripe_intake_orders WHERE status='pending'")[0]
    assert act(other,'cancel',order=oid2).status_code==303
    with a.db() as db:assert si.order(db,oid2)['status']=='expired'

def test_live_key_refused(env,monkeypatch):
    monkeypatch.setenv('STRIPE_INTAKE_MODE','test-only');monkeypatch.setenv('STRIPE_TEST_SECRET_KEY','sk_live_not_allowed');monkeypatch.setenv('ONBOARDING_DEMO_FEE_CENTS','9900');c=login('client@example.test',env)
    assert start(c,first_slot()).status_code==503
    with a.db() as db:assert a.scalar(db,'SELECT COUNT(*) FROM stripe_intake_orders')==0

def test_signed_webhook_and_complete_intake(env,monkeypatch):
    import time,hmac,hashlib,json
    fake=config(monkeypatch);secret='whsec_testonly';monkeypatch.setenv('STRIPE_TEST_WEBHOOK_SECRET',secret)
    c=login('client@example.test',env);o=login('owner@example.test',env);slot=first_slot();assert start(c,slot).status_code==303;row=getorder();oid=row['id'];fake.paid(oid)
    evt={'livemode':False,'type':'checkout.session.completed','data':{'object':fake.sessions[row['session_id']]}}
    def send(event=evt,age=0,bad=False):
        raw=json.dumps(event).encode();ts=str(int(time.time())-age);sig=hmac.new(secret.encode(),ts.encode()+b'.'+raw,hashlib.sha256).hexdigest();return c.post('/stripe-intake/webhook',content=raw,headers={'Stripe-Signature':f't={ts},v1={"0"*64 if bad else sig}'})
    assert send(bad=True).status_code==400 and send(age=301).status_code==400
    assert send(event=evt|{'livemode':True}).status_code==400
    assert getorder()['status']=='pending';assert send().status_code==200;assert send().status_code==200
    assert getorder()['status']=='booked';aid=getorder()['appointment_id'];uid=c.get('/portal/export').json()['profile']['id'];elapsed(slot)
    assert intake_post(o,'complete',user=uid,attended='yes').status_code==303
    assert intake_post(o,'approve',user=uid,**DEFAULT).status_code==303
    rev=c.get('/portal/export').json()['companion_intake'][0]['revision'];assert intake_post(c,'confirm',agree='yes',revision=rev,appointment=aid).status_code==303
    assert post(c,'consent',adult='yes',agree='yes',version=cp.VERSION).status_code==303
    assert post(c,'subscribe',confirm='yes').status_code==303
    assert post(c,'chat',message='What should I do today?').status_code==200
