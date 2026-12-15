"""Optional Stripe test-mode intake Checkout. No live key, no real client data.
Authoritative retrieval, durable holds, idempotent creation/refund. Local polling only.
"""
from request_security import bounded_body, token_equal
import os,time,secrets,hmac,re,hashlib,json
from datetime import datetime,timezone
from urllib.parse import parse_qs,urlsplit
import httpx
from fastapi import Request
from fastapi.responses import RedirectResponse

SCHEMA='''CREATE TABLE IF NOT EXISTS stripe_intake_orders(
 id TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),slot_id INTEGER NOT NULL REFERENCES slots(id),
 amount INTEGER NOT NULL CHECK(amount>0),created INTEGER NOT NULL,expires INTEGER NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('pending','booked','expired','refund_due','refunded')),
 session_id TEXT UNIQUE,payment_intent TEXT UNIQUE,appointment_id INTEGER UNIQUE REFERENCES appointments(id),refund_id TEXT UNIQUE,cancel_requested INTEGER NOT NULL DEFAULT 0 CHECK(cancel_requested IN (0,1))
 );
 CREATE UNIQUE INDEX IF NOT EXISTS stripe_intake_pending_user ON stripe_intake_orders(user_id) WHERE status='pending';
 CREATE UNIQUE INDEX IF NOT EXISTS stripe_intake_pending_slot ON stripe_intake_orders(slot_id) WHERE status='pending';'''

def enabled():return os.getenv('STRIPE_INTAKE_MODE')=='test-only'
def key():
    k=os.getenv('STRIPE_TEST_SECRET_KEY','')
    if not enabled() or not re.fullmatch(r'(?:sk|rk)_test_[A-Za-z0-9]+',k):raise ValueError('Configure an explicit Stripe test-mode key.')
    return k

def api(method,path,data=None,idem=None):
    headers={'Authorization':'Bearer '+key()}
    if idem:headers['Idempotency-Key']=idem
    with httpx.Client(timeout=15,follow_redirects=False) as client:
        r=client.request(method,'https://api.stripe.com/v1/'+path,data=data,headers=headers);r.raise_for_status();obj=r.json()
    if not isinstance(obj,dict) or obj.get('livemode') is not False:raise ValueError('Expected a Stripe test-mode object.')
    return obj

def hold_conflict(c,s):
    return c.execute("SELECT 1 FROM stripe_intake_orders o JOIN slots s ON s.id=o.slot_id WHERE o.status='pending' AND s.starts<? AND s.ends>?",(s['ends'],s['starts'])).fetchone()

def order(c,oid):return c.execute('SELECT * FROM stripe_intake_orders WHERE id=?',(oid,)).fetchone()
def validate_session(o,s):
    if (s.get('livemode') is not False or not re.fullmatch(r'cs_test_[A-Za-z0-9]+',str(s.get('id',''))) or (o['session_id'] and s['id']!=o['session_id']) or s.get('client_reference_id')!=o['id'] or s.get('mode')!='payment' or s.get('currency')!='usd' or s.get('amount_total')!=o['amount']):raise ValueError('Checkout reconciliation mismatch.')

def checkout_url(s):
    url=s.get('url','');u=urlsplit(url)
    if u.scheme!='https' or u.netloc!='checkout.stripe.com' or not u.path.startswith('/c/pay/'):raise ValueError('Unexpected checkout URL.')
    return url

def create_session(a,oid,base):
    with a.db() as c:o=dict(order(c,oid))
    if o['status']!='pending':raise ValueError('Order no longer pending.')
    if o['session_id']:s=api('GET','checkout/sessions/'+o['session_id'])
    else:
        if int(time.time())>o['created']+23*3600:raise ValueError('Creation retry window elapsed; manual test reconciliation required.')
        s=api('POST','checkout/sessions',{
            'mode':'payment','payment_method_types[0]':'card','client_reference_id':oid,
            'line_items[0][price_data][currency]':'usd','line_items[0][price_data][unit_amount]':str(o['amount']),
            'line_items[0][price_data][product_data][name]':'Synthetic personalization session','line_items[0][quantity]':'1',
            'success_url':base+'/stripe-intake','cancel_url':base+'/stripe-intake','expires_at':str(o['expires'])},'intake-create-'+oid)
    validate_session(o,s)
    with a.db(True) as c:
        current=order(c,oid);validate_session(current,s)
        if current['status']!='pending':raise ValueError('Order no longer pending.')
        c.execute('UPDATE stripe_intake_orders SET session_id=? WHERE id=?',(s['id'],oid))
    return s

def reconcile(a,oid):
    import onboarding
    with a.db() as c:o=dict(order(c,oid))
    if o['status'] not in ('pending','booked','refund_due'):return o['status']
    if o['status']=='pending':
        if not o['session_id']:raise ValueError('Retry checkout creation first; hold retained.')
        s=api('GET','checkout/sessions/'+o['session_id']);validate_session(o,s)
        with a.db(True) as c:
            o=order(c,oid);validate_session(o,s)
            if o['status']!='pending':return o['status']
            if s.get('status')=='expired' and s.get('payment_status')=='unpaid':
                c.execute("UPDATE stripe_intake_orders SET status='expired' WHERE id=?",(oid,));return 'expired'
            if s.get('status')!='complete' or s.get('payment_status')!='paid':return 'pending'
            pi=s.get('payment_intent');
            if not isinstance(pi,str) or not re.fullmatch(r'pi_[A-Za-z0-9]+',pi):raise ValueError('Missing payment intent.')
            slot=a.one(c,'SELECT * FROM slots WHERE id=?',o['slot_id']);p=onboarding.profile(c,o['user_id'])
            conflict=a.one(c,"SELECT 1 FROM appointments a JOIN slots s ON s.id=a.slot_id WHERE a.status!='cancelled' AND s.starts<? AND s.ends>?",slot['ends'],slot['starts'])
            if o['cancel_requested'] or slot['closed'] or conflict or (p and p['appointment_status']!='cancelled') or slot['starts']<=datetime.now(timezone.utc).isoformat():
                c.execute("UPDATE stripe_intake_orders SET status='refund_due',payment_intent=? WHERE id=?",(pi,oid));return 'refund_due'
            aid=c.execute("INSERT INTO appointments(user_id,slot_id,status) VALUES(?,?,'booked')",(o['user_id'],o['slot_id'])).lastrowid
            c.execute('DELETE FROM companion_intakes WHERE user_id=?',(o['user_id'],));c.execute('INSERT INTO companion_intakes(user_id,appointment_id,version) VALUES(?,?,?)',(o['user_id'],aid,onboarding.VERSION))
            c.execute("UPDATE stripe_intake_orders SET status='booked',payment_intent=?,appointment_id=? WHERE id=?",(pi,aid,oid));u=a.one(c,'SELECT email FROM users WHERE id=?',o['user_id']);a.job(c,u['email'],'appointment','Test-mode paid intake booked.',f'appointment:{aid}');a.audit(c,None,'stripe_test_intake_booked',oid);return 'booked'
    # Cancelled bookings move to refund_due atomically via onboarding.refund.
    if o['status']=='booked':return 'booked'
    # A refund is not marked complete until Stripe confirms success. Retrying the same key is idempotent.
    r=api('GET','refunds/'+o['refund_id']) if o['refund_id'] else api('POST','refunds',{'payment_intent':o['payment_intent'],'amount':str(o['amount'])},'intake-refund-'+oid)
    if r.get('payment_intent')!=o['payment_intent'] or r.get('amount')!=o['amount'] or not re.fullmatch(r're_[A-Za-z0-9]+',str(r.get('id',''))) or (o['refund_id'] and r['id']!=o['refund_id']):raise ValueError('Refund reconciliation mismatch.')
    with a.db(True) as c:
        current=order(c,oid)
        if current['status']!='refund_due':return current['status']
        status='refunded' if r.get('status')=='succeeded' else 'refund_due'
        c.execute('UPDATE stripe_intake_orders SET status=?,refund_id=? WHERE id=?',(status,r['id'],oid));return status

def verify_event(raw,header,secret,now=None):
    if not secret.startswith('whsec_') or len(header)>4096:raise ValueError('Invalid webhook configuration or header.')
    fields=[part.split('=',1) for part in header.split(',') if '=' in part]
    ts=[v for k,v in fields if k=='t'];sigs=[v for k,v in fields if k=='v1']
    if len(ts)!=1 or not re.fullmatch(r'[0-9]{1,12}',ts[0]) or abs((int(time.time()) if now is None else now)-int(ts[0]))>300:raise ValueError('Stale or invalid webhook.')
    digest=hmac.new(secret.encode(),ts[0].encode()+b'.'+raw,hashlib.sha256).hexdigest()
    if not any(re.fullmatch(r'[0-9a-f]{64}',v) and hmac.compare_digest(v,digest) for v in sigs):raise ValueError('Invalid webhook signature.')
    event=json.loads(raw)
    if not isinstance(event,dict) or event.get('livemode') is not False:raise ValueError('Test-mode events only.')
    return event

def register(a):
    @a.app.post('/stripe-intake/webhook')
    async def webhook(req:Request):
        import asyncio
        try:key()
        except ValueError:a.fail(503,'Stripe test mode not configured.')
        secret=os.getenv('STRIPE_TEST_WEBHOOK_SECRET','')
        if not secret.startswith('whsec_'):a.fail(503,'Test webhook not configured.')
        chunks=[];size=0
        async for chunk in req.stream():
            size+=len(chunk)
            if size>262144:a.fail(413,'Webhook too large.')
            chunks.append(chunk)
        try:event=verify_event(b''.join(chunks),req.headers.get('stripe-signature',''),secret)
        except (ValueError,TypeError,UnicodeError):a.fail(400,'Invalid test webhook.')
        if event.get('type') not in ('checkout.session.completed','checkout.session.expired'):return {'received':True}
        try:
            obj=event['data']['object'];oid=obj['client_reference_id']
            if not isinstance(oid,str) or not re.fullmatch(r'[0-9a-f]{48}',oid):return {'received':True}
            with a.db(True) as c:
                o=order(c,oid)
                if not o:return {'received':True}
                validate_session(o,obj)
                if not o['session_id'] and o['status']=='pending':c.execute('UPDATE stripe_intake_orders SET session_id=? WHERE id=?',(obj['id'],oid))
            await asyncio.to_thread(reconcile,a,oid)
        except (ValueError,TypeError,KeyError,AttributeError):a.fail(409,'Test webhook reconciliation mismatch.')
        except httpx.HTTPError:a.fail(503,'Test provider temporarily unavailable; retry.')
        return {'received':True}
    @a.app.get('/stripe-intake')
    def view(req:Request):
        with a.db() as c:
            u=a.auth(c,req);rows=a.allrows(c,'SELECT o.*,s.starts FROM stripe_intake_orders o JOIN slots s ON s.id=o.slot_id '+('WHERE o.user_id=? ' if u['role']=='client' else '')+'ORDER BY o.created DESC',*([u['id']] if u['role']=='client' else []));return a.page(req,c,'stripe_intake.html',rows=rows,enabled=enabled())
    @a.app.post('/stripe-intake/{action}')
    async def act(req:Request,action:str):
        import onboarding,asyncio
        if req.headers.get('origin') and req.headers['origin']!=str(req.base_url).rstrip('/'):a.fail(403,'Invalid origin.')
        if not req.headers.get('content-type','').startswith('application/x-www-form-urlencoded'):a.fail(415,'Invalid form.')
        raw=await bounded_body(req,4096)
        try:f={k:v[-1] for k,v in parse_qs(raw.decode(),max_num_fields=8).items()}
        except (ValueError,UnicodeError):a.fail(400,'Invalid form.')
        try:key()
        except ValueError:a.fail(503,'Stripe test mode not configured.')
        with a.db(True) as c:
            u=a.auth(c,req);uid=u['id']
            if not token_equal(u['csrf'],f.get('csrf','')):a.fail(403,'Invalid CSRF.')
            if action=='start':
                if u['role']!='client' or u['region']!='NY' or f.get('agree')!='yes' or f.get('pay')!='yes':a.fail(403,'Explicit synthetic intake and fee consent required.')
                fee=onboarding.demo_fee();p=onboarding.profile(c,uid)
                if fee<50 or f.get('amount')!=str(fee):a.fail(409,'Review configured test fee (minimum $0.50).')
                if (p and p['appointment_status']!='cancelled') or a.one(c,"SELECT 1 FROM stripe_intake_orders WHERE user_id=? AND status IN ('pending','refund_due')",uid):a.fail(409,'Resolve existing intake order first.')
                sid=a.integer(f.get('slot'));slot=next((s for s in onboarding.available(a,c) if s['id']==sid),None);now=int(time.time());expires=now+3600
                if not slot or datetime.fromisoformat(slot['starts']).timestamp()<=expires:a.fail(409,'Select a slot more than one hour away.')
                oid=secrets.token_hex(24);c.execute("INSERT INTO stripe_intake_orders(id,user_id,slot_id,amount,created,expires,status) VALUES(?,?,?,?,?,?,'pending')",(oid,uid,sid,fee,now,expires))
            elif action in ('retry','refresh','cancel'):
                oid=f.get('order','');o=order(c,oid)
                if not o or (u['role']=='client' and o['user_id']!=uid):a.fail(404,'Order not found.')
                if action=='retry' and (u['role']!='client' or o['cancel_requested']):a.fail(403,'Client checkout unavailable.')
                if action=='cancel':
                    if o['status']!='pending':a.fail(409,'Only pending checkout can be cancelled here.')
                    c.execute('UPDATE stripe_intake_orders SET cancel_requested=1 WHERE id=?',(oid,))
            else:a.fail(404,'Unknown action.')
        try:
            if action in ('start','retry'):
                s=await asyncio.to_thread(create_session,a,oid,str(req.base_url).rstrip('/'))
                if s.get('status')=='open':
                    with a.db() as c:cancelled=order(c,oid)['cancel_requested']
                    if not cancelled:return RedirectResponse(checkout_url(s),303)
            if action=='cancel':
                with a.db() as c:current=dict(order(c,oid))
                if current['session_id']:
                    try:await asyncio.to_thread(api,'POST','checkout/sessions/'+current['session_id']+'/expire',{},'intake-expire-'+oid)
                    except httpx.HTTPError:pass # May have completed before expiry; retrieve authoritative state.
            await asyncio.to_thread(reconcile,a,oid)
        except (ValueError,httpx.HTTPError,KeyError,TypeError):return a.redirect('/stripe-intake','Test payment not confirmed. Order retained for reconciliation; retry or contact owner.')
        return a.redirect('/stripe-intake')
