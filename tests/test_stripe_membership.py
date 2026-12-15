import copy,time,json,hashlib,hmac
import httpx
import app as a
import companion as cp
import stripe_membership as sm
from test_workflows import env,login,token
from test_onboarding import prepare,intake_post
from test_companion import post

class Billing:
    def __init__(self):self.cs={};self.sub={};self.inv={};self.ch={};self.fail=False
    def __call__(self,method,path,data=None,idem=None):
        if self.fail:raise httpx.ConnectError('synthetic outage')
        if path=='checkout/sessions':
            oid=data['client_reference_id'];sid='cs_test_'+oid
            assert data['mode']=='subscription' and data['line_items[0][price_data][recurring][interval]']=='month' and data['subscription_data[metadata][membership_order]']==oid
            return copy.deepcopy(self.cs.setdefault(sid,dict(id=sid,livemode=False,client_reference_id=oid,mode='subscription',currency='usd',amount_total=2900,status='open',payment_status='unpaid',url='https://checkout.stripe.com/c/pay/'+sid)))
        k=path.split('/')[-1]
        if path.endswith('/expire'):
            r=self.cs[path.split('/')[2]];r['status']='expired';return copy.deepcopy(r)
        if path.startswith('checkout/sessions/'):return copy.deepcopy(self.cs[k])
        if path.startswith('subscriptions/'):
            if method=='POST':self.sub[k]['cancel_at_period_end']=True
            return copy.deepcopy(self.sub[k])
        if path.startswith('invoices/'):return copy.deepcopy(self.inv[k])
        if path.startswith('charges/'):return copy.deepcopy(self.ch[k])
        raise AssertionError(path)
    def paid(self,oid,cycle=1):
        sid='sub_'+oid;cid='cus_'+oid;iid='in_'+oid+str(cycle);ch='ch_'+oid+str(cycle);start=int(time.time())-10;end=start+30*86400
        self.cs['cs_test_'+oid].update(status='complete',payment_status='paid',subscription=sid,customer=cid)
        self.sub[sid]=dict(id=sid,livemode=False,customer=cid,metadata={'membership_order':oid},items={'has_more':False,'data':[{'id':'si_'+oid,'quantity':1,'price':{'id':'price_'+oid,'unit_amount':2900,'currency':'usd','recurring':{'interval':'month','interval_count':1}}}]},status='active',latest_invoice=iid,current_period_start=start,current_period_end=end,cancel_at_period_end=False)
        self.inv[iid]=dict(id=iid,livemode=False,subscription=sid,customer=cid,currency='usd',status='paid',paid=True,amount_paid=2900,total=2900,paid_out_of_band=False,charge=ch,lines={'has_more':False,'data':[{'subscription':sid,'subscription_item':'si_'+oid,'price':{'id':'price_'+oid},'amount':2900,'quantity':1,'proration':False,'type':'subscription','period':{'start':start,'end':end}}]})
        self.ch[ch]=dict(id=ch,livemode=False,invoice=iid,customer=cid,currency='usd',amount=2900,paid=True,status='succeeded',amount_refunded=0,disputed=False)
        return sid,iid,ch

def config(mp):
    mp.setenv('STRIPE_MEMBERSHIP_MODE','test-only');mp.setenv('STRIPE_TEST_SECRET_KEY','sk_test_mock');mp.setenv('STRIPE_MEMBERSHIP_WEBHOOK_SECRET','whsec_synthetic');f=Billing();mp.setattr(sm,'api',f);return f

def act(c,action,**f):return c.post('/stripe-membership/'+action,data={'csrf':token(c,'/stripe-membership'),**f},follow_redirects=False)
def begin(c):return act(c,'start',confirm='yes',amount=2900)
def oid(c):return c.get('/portal/export').json()['stripe_test_membership_orders'][0]['id']
def access(c):return post(c,'chat',message='What should I do today?').status_code
def ready(c,o):
    uid=prepare(c,o);assert post(c,'consent',adult='yes',agree='yes',version=cp.VERSION).status_code==303;return uid

def send(c,typ,obj,bad=False,age=0):
    raw=json.dumps({'livemode':False,'type':typ,'data':{'object':obj}}).encode();ts=str(int(time.time())-age);sig=hmac.new(b'whsec_synthetic',ts.encode()+b'.'+raw,hashlib.sha256).hexdigest()
    return c.post('/stripe-membership/webhook',content=raw,headers={'Stripe-Signature':f't={ts},v1={"0"*64 if bad else sig}'})

def test_paid_invoice_entitlement_and_webhook_replay(env,monkeypatch):
    f=config(monkeypatch);c=login('client@example.test',env);other=login('other@example.test',env);o=login('owner@example.test',env)
    assert begin(c).status_code==403
    ready(c,o);assert post(c,'subscribe',confirm='yes').status_code==409
    r=begin(c);assert r.status_code==303 and r.headers['location'].startswith('https://checkout.stripe.com/');k=oid(c)
    assert begin(c).status_code==409 and access(c)==403
    assert act(other,'refresh',order=k).status_code==404
    assert act(c,'refresh',order=k).status_code==303 and access(c)==403
    sid,iid,ch=f.paid(k);obj=f.cs['cs_test_'+k]
    assert send(c,'checkout.session.completed',obj,bad=True).status_code==400
    assert send(c,'checkout.session.completed',obj,age=301).status_code==400
    assert access(c)==403
    assert send(c,'checkout.session.completed',obj).status_code==200 and access(c)==200
    assert send(c,'invoice.paid',f.inv[iid]).status_code==200
    with a.db() as db:assert a.scalar(db,'SELECT COUNT(*) FROM stripe_membership_invoices')==1 and a.scalar(db,'SELECT COUNT(*) FROM companion_charges')==0
    assert not other.get('/portal/export').json()['stripe_test_membership_invoices']
    f.sub[sid]['status']='past_due';assert send(c,'invoice.payment_failed',f.inv[iid]).status_code==200 and access(c)==403
    assert send(c,'invoice.paid',f.inv[iid]).status_code==200 and access(c)==403
    sid,iid,ch=f.paid(k,2);assert send(c,'invoice.paid',f.inv[iid]).status_code==200 and access(c)==200
    assert len(c.get('/portal/export').json()['stripe_test_membership_invoices'])==2
    assert act(c,'cancel',order=k).status_code==303 and f.sub[sid]['cancel_at_period_end'] and access(c)==200
    f.sub[sid]['status']='canceled';assert sm.tick(a)['errors']==0 and access(c)==403

def test_mismatch_outage_refund_and_freshness(env,monkeypatch):
    f=config(monkeypatch);c=login('client@example.test',env);o=login('owner@example.test',env);ready(c,o);begin(c);k=oid(c);sid,iid,ch=f.paid(k)
    f.inv[iid]['amount_paid']=1;assert act(c,'refresh',order=k).status_code==303 and access(c)==403
    f.inv[iid]['amount_paid']=2900;assert act(c,'refresh',order=k).status_code==303 and access(c)==200
    with a.db(True) as db:db.execute('UPDATE stripe_membership_orders SET verified=?',(int(time.time())-601,))
    assert access(c)==403 and sm.tick(a)['errors']==0 and access(c)==200
    f.fail=True;assert sm.tick(a)['errors']==1 and access(c)==403
    f.fail=False;f.ch[ch]['amount_refunded']=100;assert send(c,'charge.refunded',f.ch[ch]).status_code==200 and access(c)==403
    assert c.get('/portal/export').json()['stripe_test_membership_invoices'][0]['valid']==0
    f.ch[ch]['amount_refunded']=0;f.ch[ch]['disputed']=True;assert sm.tick(a)['errors']==0 and access(c)==403
    f.ch[ch]['disputed']=False;assert sm.tick(a)['errors']==0 and access(c)==200
    assert post(c,'withdraw').status_code==303 and access(c)==403
    assert sm.tick(a)['errors']==0 and f.sub[sid]['cancel_at_period_end'] and access(c)==403
    monkeypatch.delenv('STRIPE_MEMBERSHIP_MODE');assert post(c,'subscribe',confirm='yes').status_code==409

def test_expiry_live_keys_and_revoke_pending(env,monkeypatch):
    f=config(monkeypatch);c=login('client@example.test',env);o=login('owner@example.test',env);uid=ready(c,o)
    monkeypatch.setenv('STRIPE_TEST_SECRET_KEY','sk_live_no');assert begin(c).status_code==503
    monkeypatch.setenv('STRIPE_TEST_SECRET_KEY','sk_test_mock');assert begin(c).status_code==303;k=oid(c)
    assert act(c,'cancel',order=k).status_code==303
    with a.db() as db:assert sm.order(db,k)['status']=='expired'
    assert begin(c).status_code==303
    with a.db() as db:k=sm.owned(db,uid)['id']
    assert intake_post(o,'revoke',user=uid).status_code==303
    assert sm.tick(a)['errors']==0 and access(c)==403
    with a.db() as db:assert sm.order(db,k)['status']=='expired' and sm.order(db,k)['revoked']==1

def test_transport_version_and_live_key(monkeypatch):
    monkeypatch.setenv('STRIPE_MEMBERSHIP_MODE','test-only');monkeypatch.setenv('STRIPE_TEST_SECRET_KEY','sk_test_mock');calls=[]
    real=httpx.Client
    def handler(req):
        calls.append(req);assert req.headers['Stripe-Version']=='2024-06-20';assert req.headers['Authorization']=='Bearer sk_test_mock';assert req.url.host=='api.stripe.com';assert req.headers['Idempotency-Key']=='test-key'
        return httpx.Response(200,json={'id':'sub_test','livemode':False})
    monkeypatch.setattr(sm.httpx,'Client',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
    assert sm.api('POST','subscriptions/sub_test',{'cancel_at_period_end':'true'},'test-key')['id']=='sub_test'
    monkeypatch.setenv('STRIPE_TEST_SECRET_KEY','sk_live_mock')
    import pytest
    with pytest.raises(ValueError):sm.api('POST','subscriptions/sub_test',{},'test-key')
    assert len(calls)==1
