"""Synthetic-only Stripe Billing. Invoice-backed short-lived entitlement, separate ledger."""
import service_control
from booking_store import BookingStore
from request_security import bounded_body, token_equal
import os,time,re,secrets,hmac,asyncio
from urllib.parse import parse_qs
import httpx
from fastapi import Request, HTTPException
from fastapi.responses import RedirectResponse
from stripe_intake import verify_event,checkout_url

PRICE=2900
FRESH=600
SCHEMA='''CREATE TABLE IF NOT EXISTS stripe_membership_orders(
 id TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),amount INTEGER NOT NULL,
 created INTEGER NOT NULL,expires INTEGER NOT NULL,appointment_id INTEGER NOT NULL,revision INTEGER NOT NULL,
 status TEXT NOT NULL DEFAULT 'pending',session_id TEXT UNIQUE,subscription_id TEXT UNIQUE,
 customer_id TEXT,period_end INTEGER NOT NULL DEFAULT 0,verified INTEGER NOT NULL DEFAULT 0,
 cancel_requested INTEGER NOT NULL DEFAULT 0,revoked INTEGER NOT NULL DEFAULT 0,renew INTEGER NOT NULL DEFAULT 0,
 generation INTEGER NOT NULL DEFAULT 0);
CREATE UNIQUE INDEX IF NOT EXISTS stripe_membership_open ON stripe_membership_orders(user_id) WHERE status NOT IN ('expired','canceled','incomplete_expired');
CREATE TABLE IF NOT EXISTS stripe_membership_invoices(
 id TEXT PRIMARY KEY,order_id TEXT NOT NULL REFERENCES stripe_membership_orders(id),amount INTEGER NOT NULL,
 period_start INTEGER NOT NULL,period_end INTEGER NOT NULL,verified INTEGER NOT NULL,valid INTEGER NOT NULL);
'''
def enabled():return os.getenv('STRIPE_MEMBERSHIP_MODE')=='test-only'
def key():
    k=os.getenv('STRIPE_TEST_SECRET_KEY','')
    if not enabled() or not re.fullmatch(r'(?:sk|rk)_test_[A-Za-z0-9]+',k):raise ValueError('Test mode credentials required.')
    return k

def api(method,path,data=None,idem=None):
    headers={'Authorization':'Bearer '+key(),'Stripe-Version':'2024-06-20'}
    if idem:headers['Idempotency-Key']=idem
    with httpx.Client(timeout=15,follow_redirects=False) as client:
        r=client.request(method,'https://api.stripe.com/v1/'+path,data=data,headers=headers);r.raise_for_status();obj=r.json()
    if not isinstance(obj,dict) or obj.get('livemode') is not False:raise ValueError('Expected test object.')
    return obj

def owned(c,uid):return BookingStore(c,'sqlite').one('membership_owned',uid)
def order(c,oid):return BookingStore(c,'sqlite').one('membership_order',oid)
def managed(c,uid):return enabled() or owned(c,uid) is not None


def entitlement_shared(store,uid,now):
    """Read only a current, invoice-backed entitlement; no provider calls."""
    import onboarding, companion
    from datetime import datetime,timezone
    r=store.one('membership_owned',uid)
    if not r or r['revoked'] or r['status']!='active' or not 0<r['verified']<=now<r['verified']+FRESH or r['period_end']<=now:return None
    p=store.one('profile_full',uid)
    if not p or p['appointment_status']!='completed' or p['version']!=onboarding.VERSION or not p['approved'] or not p['confirmed'] or p['ends']>datetime.fromtimestamp(now,timezone.utc).isoformat():return None
    if p['appointment_id']!=r['appointment_id'] or p['revision']!=r['revision']:return None
    if not store.one('membership_consent',uid,companion.VERSION):return None
    if not store.one('membership_paid_evidence',r['id'],r['amount'],r['period_end'],r['verified'],now,now):return None
    return {'price':r['amount'],'period_end':min(r['period_end'],r['verified']+FRESH),'renew':0 if r['cancel_requested'] else r['renew'],'cycle':0}


def entitlement(c,uid):
    if not enabled():return None
    try:key()
    except ValueError:return None
    return entitlement_shared(BookingStore(c,'sqlite'),uid,int(time.time()))

def revoke(c,uid):
    c.execute("UPDATE stripe_membership_orders SET revoked=1,cancel_requested=1,period_end=0,renew=0,generation=generation+1 WHERE user_id=? AND status NOT IN ('expired','canceled','incomplete_expired')",(uid,))

def ident(value,prefix):
    if not isinstance(value,str) or not re.fullmatch(re.escape(prefix)+r'[A-Za-z0-9]+',value):raise ValueError('Invalid provider identifier.')
    return value

def session_check(o,s):
    ident(s.get('id'),'cs_test_')
    if s.get('livemode') is not False or s.get('mode')!='subscription' or s.get('client_reference_id')!=o['id'] or s.get('currency')!='usd' or s.get('amount_total')!=o['amount'] or (o['session_id'] and s['id']!=o['session_id']):raise ValueError('Checkout mismatch.')

def reserve_checkout(store,actor,oid,confirmed,amount,now=None):
    """Reserve one test order under the shared writer lock; no provider calls."""
    import onboarding,companion
    from datetime import datetime,timezone
    now=int(time.time()) if now is None else now
    if actor['role']!='client' or actor['region']!='NY' or confirmed is not True or amount!=str(PRICE):
        raise HTTPException(403,'Confirmed onboarding and billing consent required.')
    uid=actor['id'];p=store.one('profile_full',uid)
    if not p or p['appointment_status']!='completed' or p['version']!=onboarding.VERSION or not p['approved'] or not p['confirmed'] or p['ends']>datetime.fromtimestamp(now,timezone.utc).isoformat() or not store.one('membership_consent',uid,companion.VERSION):
        raise HTTPException(403,'Confirmed onboarding and billing consent required.')
    if store.one('membership_open',uid):raise HTTPException(409,'Existing subscription or pending checkout.')
    store.execute('membership_reserve',oid,uid,PRICE,now,now+3600,p['appointment_id'],p['revision'])
    return oid


def bind_session(store,oid,s):
    """Retain a verified test checkout ID even if cancellation raced creation."""
    r=store.one('membership_order',oid)
    if not r:raise ValueError('Membership order not found.')
    session_check(r,s)
    if store.execute('membership_bind',s['id'],oid,s['id']).rowcount!=1:
        raise ValueError('Checkout mapping changed.')
    return r


def request_cancel(store,oid,actor):
    """Idempotently fence any in-flight provider snapshot on first cancellation."""
    r=store.one('membership_order',oid)
    if not r or actor['role'] not in ('owner','client') or (actor['role']=='client' and r['user_id']!=actor['id']):
        raise HTTPException(404,'Membership not found.')
    store.execute('membership_cancel',oid)


def create(a,oid,base,control_snapshot):
    with a.db() as c:
        if service_control.state(c)!=control_snapshot or service_control.paused(c):raise ValueError('Checkout availability changed.')
        o=dict(order(c,oid))
    if o['status']!='pending' or o['cancel_requested']:raise ValueError('Checkout closed.')
    if o['session_id']:s=api('GET','checkout/sessions/'+o['session_id'])
    else:
        if int(time.time())>=o['expires']-1800:raise ValueError('Creation window elapsed; reconcile manually.')
        s=api('POST','checkout/sessions',{'mode':'subscription','client_reference_id':oid,'payment_method_types[0]':'card','line_items[0][price_data][currency]':'usd','line_items[0][price_data][unit_amount]':str(o['amount']),'line_items[0][price_data][recurring][interval]':'month','line_items[0][price_data][product_data][name]':'Synthetic development membership','line_items[0][quantity]':'1','subscription_data[metadata][membership_order]':oid,'success_url':base+'/stripe-membership','cancel_url':base+'/stripe-membership','expires_at':str(o['expires'])},'membership-create-'+oid)
    session_check(o,s)
    with a.db(True) as c:
        r=bind_session(BookingStore(c,'sqlite'),oid,s)
        if r['cancel_requested'] or service_control.state(c)!=control_snapshot:raise_after=True
        else:raise_after=False
    if raise_after:raise ValueError('Cancellation pending or checkout availability changed.')
    return s

def sub_check(o,s,sid,cid):
    if s.get('livemode') is not False or s.get('id')!=sid or s.get('customer')!=cid or s.get('metadata',{}).get('membership_order')!=o['id']:raise ValueError('Subscription identity mismatch.')
    items=s['items'];lines=items['data']
    if items.get('has_more') is not False or len(lines)!=1:raise ValueError('Unexpected subscription items.')
    item=lines[0];p=item['price'];ident(item['id'],'si_');ident(p['id'],'price_')
    if item.get('quantity')!=1 or p.get('unit_amount')!=o['amount'] or p.get('currency')!='usd' or p.get('recurring',{}).get('interval')!='month' or p['recurring'].get('interval_count')!=1:raise ValueError('Subscription price mismatch.')
    return item

def paid_invoice(o,s,item,sid,cid):
    iid=ident(s.get('latest_invoice'),'in_');i=api('GET','invoices/'+iid)
    if i.get('id')!=iid or i.get('livemode') is not False or i.get('subscription')!=sid or i.get('customer')!=cid or i.get('currency')!='usd':raise ValueError('Invoice identity mismatch.')
    if i.get('status')!='paid' or i.get('paid') is not True:return None
    lines=i['lines'];data=lines['data']
    if i.get('amount_paid')!=o['amount'] or i.get('total')!=o['amount'] or i.get('paid_out_of_band') is not False or lines.get('has_more') is not False or len(data)!=1:raise ValueError('Unexpected invoice total or lines.')
    l=data[0];start=l['period']['start'];end=l['period']['end']
    if l.get('subscription')!=sid or l.get('subscription_item')!=item['id'] or l.get('price',{}).get('id')!=item['price']['id'] or l.get('amount')!=o['amount'] or l.get('quantity')!=1 or l.get('proration') is not False or l.get('type')!='subscription' or type(start)!=int or type(end)!=int or not 27*86400<=end-start<=32*86400 or start!=s.get('current_period_start') or end!=s.get('current_period_end'):raise ValueError('Invalid paid service period.')
    ch=ident(i.get('charge'),'ch_');charge=api('GET','charges/'+ch)
    if charge.get('id')!=ch or charge.get('livemode') is not False or charge.get('invoice')!=iid or charge.get('customer')!=cid or charge.get('currency')!='usd' or charge.get('amount')!=o['amount']:raise ValueError('Charge mismatch.')
    valid=charge.get('paid') is True and charge.get('status')=='succeeded' and charge.get('amount_refunded')==0 and charge.get('disputed') is False
    return (iid,start,end,int(valid))

TERMINAL=('expired','canceled','incomplete_expired')


def claim_reconciliation(store,oid):
    """Fence concurrent provider snapshots and fail closed during retrieval."""
    row=store.one('membership_order',oid)
    if not row:raise ValueError('Membership order not found.')
    o=dict(row)
    if o['status'] in TERMINAL:return o,None
    gen=o['generation']+1
    if store.execute('membership_claim',gen,oid,o['generation']).rowcount!=1:
        raise ValueError('Membership generation changed.')
    return o,gen


def apply_reconciliation(store,oid,gen,status,sid,cid,end,renew,inv,now):
    """Apply a verified snapshot in the caller-owned writer transaction."""
    r=store.one('membership_order',oid)
    if not r or r['generation']!=gen:return 'superseded'
    if (sid and r['subscription_id'] and r['subscription_id']!=sid) or (cid and r['customer_id'] and r['customer_id']!=cid):
        raise ValueError('Provider mapping changed.')
    if inv:
        iid,start,finish,valid=inv
        previous=store.one('membership_invoice',iid)
        if previous and (previous['order_id']!=oid or previous['amount']!=r['amount'] or previous['period_start']!=start or previous['period_end']!=finish):
            raise ValueError('Invoice mapping changed.')
        store.execute('membership_invoice_upsert',iid,oid,r['amount'],start,finish,now,valid)
    end=0 if r['revoked'] or status!='active' else end
    renew=0 if r['revoked'] or r['cancel_requested'] or status!='active' else renew
    if store.execute('membership_apply',status,sid,cid,end,renew,now,oid,gen).rowcount!=1:
        raise ValueError('Membership generation changed.')
    return status


def reconcile(a,oid):
    with a.db(True) as c:
        o,gen=claim_reconciliation(BookingStore(c,'sqlite'),oid)
        if gen is None:return o['status']
    if not o['session_id']:raise ValueError('Retry checkout creation or resolve unknown checkout manually.')
    cs=api('GET','checkout/sessions/'+o['session_id']);session_check(o,cs)
    if cs.get('status')=='open' and o['cancel_requested']:
        try:api('POST','checkout/sessions/'+o['session_id']+'/expire',{},'membership-expire-'+oid)
        except httpx.HTTPError:pass
        cs=api('GET','checkout/sessions/'+o['session_id']);session_check(o,cs)
    sid=cid=None;end=renew=0;inv=None;status='pending'
    if cs.get('status')=='expired' and cs.get('payment_status')=='unpaid':status='expired'
    elif cs.get('status')=='complete':
        sid=ident(cs.get('subscription'),'sub_');cid=ident(cs.get('customer'),'cus_')
        if (o['subscription_id'] and o['subscription_id']!=sid) or (o['customer_id'] and o['customer_id']!=cid):raise ValueError('Provider mapping changed.')
        s=api('GET','subscriptions/'+sid);item=sub_check(o,s,sid,cid)
        if o['cancel_requested'] and s.get('status') not in ('canceled','incomplete_expired') and s.get('cancel_at_period_end') is not True:
            api('POST','subscriptions/'+sid,{'cancel_at_period_end':'true'},'membership-cancel-'+oid)
            s=api('GET','subscriptions/'+sid);item=sub_check(o,s,sid,cid)
            if s.get('cancel_at_period_end') is not True and s.get('status') not in ('canceled','incomplete_expired'):raise ValueError('Cancellation unconfirmed.')
        status=s.get('status')
        if status not in ('active','past_due','unpaid','incomplete','incomplete_expired','canceled','paused','trialing'):raise ValueError('Unknown subscription status.')
        if status=='active':
            inv=paid_invoice(o,s,item,sid,cid)
            if inv and inv[3] and inv[1]<=int(time.time())<inv[2]:end=inv[2]
        renew=int(status=='active' and s.get('cancel_at_period_end') is False and not o['cancel_requested'])
    with a.db(True) as c:
        return apply_reconciliation(BookingStore(c,'sqlite'),oid,gen,status,sid,cid,end,renew,inv,int(time.time()))

def tick(a,limit=100):
    if not enabled():return {'checked':0,'errors':0}
    with a.db() as c:ids=[r[0] for r in c.execute("SELECT id FROM stripe_membership_orders WHERE status NOT IN ('expired','canceled','incomplete_expired') ORDER BY verified,created LIMIT ?",(limit,))]
    errors=0
    for oid in ids:
        try:reconcile(a,oid)
        except (ValueError,httpx.HTTPError,KeyError,TypeError,AttributeError):errors+=1
    return {'checked':len(ids),'errors':errors}

def register(a):
    import companion as cp,onboarding
    @a.app.get('/stripe-membership')
    def view(req:Request):
        with a.db() as c:
            u=a.auth(c,req);uid=u['id'];rows=a.allrows(c,'SELECT * FROM stripe_membership_orders '+('WHERE user_id=? ' if u['role']=='client' else '')+'ORDER BY created DESC',*([uid] if u['role']=='client' else []))
            invoices=a.allrows(c,'SELECT i.* FROM stripe_membership_invoices i JOIN stripe_membership_orders o ON o.id=i.order_id '+('WHERE o.user_id=? ' if u['role']=='client' else '')+'ORDER BY i.verified DESC',*([uid] if u['role']=='client' else []))
            return a.page(req,c,'stripe_membership.html',rows=rows,invoices=invoices,enabled=enabled(),price=PRICE,ready=u['role']=='client' and onboarding.ready(c,uid) and cp.consent(a,c,uid),chat_paused=service_control.paused(c),can_start=not owned(c,uid) or owned(c,uid)['status'] in ('expired','canceled','incomplete_expired'))
    @a.app.post('/stripe-membership/{action}')
    async def act(req:Request,action:str):
        if action=='webhook':
            try:key()
            except ValueError:a.fail(503,'Test mode unavailable.')
            raw=bytearray()
            async for chunk in req.stream():
                raw.extend(chunk)
                if len(raw)>262144:a.fail(413,'Webhook too large.')
            try:event=verify_event(bytes(raw),req.headers.get('stripe-signature',''),os.getenv('STRIPE_MEMBERSHIP_WEBHOOK_SECRET',''))
            except (ValueError,TypeError,UnicodeError):a.fail(400,'Invalid signature.')
            try:
                typ=event.get('type');obj=event['data']['object'];oid=None
                with a.db(True) as c:
                    if typ in ('checkout.session.completed','checkout.session.expired'):
                        oid=obj.get('client_reference_id');o=order(c,oid)
                        if not o:return {'received':True}
                        # Event is a routing hint only; retrieval is authoritative.
                        bind_session(BookingStore(c,'sqlite'),oid,obj)
                    elif typ in ('invoice.paid','invoice.payment_failed','customer.subscription.updated','customer.subscription.deleted'):
                        sid=obj.get('id') if typ.startswith('customer.') else obj.get('subscription');r=c.execute('SELECT id FROM stripe_membership_orders WHERE subscription_id=?',(sid,)).fetchone();oid=r[0] if r else None
                    elif typ=='charge.refunded':
                        r=c.execute('SELECT order_id FROM stripe_membership_invoices WHERE id=?',(obj.get('invoice'),)).fetchone();oid=r[0] if r else None
                    else:return {'received':True}
                if oid:await asyncio.to_thread(reconcile,a,oid)
            except (ValueError,KeyError,TypeError,AttributeError):a.fail(409,'Reconciliation mismatch.')
            except httpx.HTTPError:a.fail(503,'Retry provider reconciliation.')
            return {'received':True}
        if req.headers.get('origin') and req.headers['origin']!=str(req.base_url).rstrip('/'):a.fail(403,'Invalid origin.')
        if not req.headers.get('content-type','').startswith('application/x-www-form-urlencoded'):a.fail(415,'Invalid form.')
        raw=await bounded_body(req,8192)
        try:f={k:v[-1] for k,v in parse_qs(raw.decode(),max_num_fields=8).items()};key()
        except (ValueError,UnicodeError):a.fail(503,'Test mode unavailable or invalid form.')
        with a.db(True) as c:
            u=a.auth(c,req);uid=u['id']
            if not token_equal(u['csrf'],f.get('csrf','')):a.fail(403,'Invalid CSRF.')
            if action=='portal':
                if u['role']!='client':a.fail(403,'Client required.')
                r=owned(c,uid)
                if not r or not r['customer_id'] or not r['subscription_id']:a.fail(404,'No verified test customer.')
                oid=r['id'];customer=ident(r['customer_id'],'cus_')
            elif action=='start':
                if service_control.paused(c):a.fail(503,'New membership checkout temporarily paused.')
                control_snapshot=service_control.state(c)
                oid=reserve_checkout(BookingStore(c,'sqlite'),u,secrets.token_hex(24),f.get('confirm')=='yes',f.get('amount'))
            elif action in ('refresh','retry','cancel'):
                oid=f.get('order','');r=order(c,oid)
                if not r or (u['role']=='client' and r['user_id']!=uid):a.fail(404,'Membership not found.')
                if action=='retry':
                    if service_control.paused(c):a.fail(503,'New checkout requests temporarily paused.')
                    control_snapshot=service_control.state(c)
                if action=='retry' and (u['role']!='client' or r['cancel_requested'] or not onboarding.ready(c,uid) or not cp.consent(a,c,uid)):a.fail(403,'Checkout unavailable.')
                if action=='cancel':request_cancel(BookingStore(c,'sqlite'),oid,u)
            else:a.fail(404,'Unknown action.')
        try:
            if action=='portal':
                from urllib.parse import urlsplit,parse_qs as parse_query
                configuration=ident(os.getenv('STRIPE_TEST_PORTAL_CONFIGURATION',''),'bpc_')
                obj=await asyncio.to_thread(api,'POST','billing_portal/sessions',{'customer':customer,'configuration':configuration,'return_url':str(req.base_url).rstrip('/')+'/stripe-membership'})
                url=obj.get('url','');parts=urlsplit(url)
                if obj.get('livemode') is not False or obj.get('customer')!=customer or obj.get('configuration')!=configuration or parts.scheme!='https' or parts.netloc!='billing.stripe.com' or parts.path!='/p/session' or parts.fragment or not re.fullmatch(r'test_[A-Za-z0-9_-]+',parse_query(parts.query).get('secret',[''])[0]) or set(parse_query(parts.query))!={'secret'} or len(parse_query(parts.query)['secret'])!=1:raise ValueError('Invalid portal session.')
                with a.db() as c:
                    u=a.auth(c,req,'client');r=owned(c,u['id'])
                    if not r or r['id']!=oid or r['customer_id']!=customer:a.fail(403,'Customer changed.')
                return RedirectResponse(url,303)
            if action in ('start','retry'):
                s=await asyncio.to_thread(create,a,oid,str(req.base_url).rstrip('/'),control_snapshot)
                if s.get('status')=='open':return RedirectResponse(checkout_url(s),303)
            await asyncio.to_thread(reconcile,a,oid)
        except (ValueError,httpx.HTTPError,KeyError,TypeError,AttributeError):return a.redirect('/stripe-membership','Not verified. Order retained for reconciliation; retry or contact owner.')
        return a.redirect('/stripe-membership')
