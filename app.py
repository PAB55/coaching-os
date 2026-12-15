"""Coaching OS — loopback-only synthetic sandbox. No live providers or external sends."""
from request_security import bounded_body, token_equal
import csv, hashlib, hmac, io, os, re, secrets, sqlite3, time
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta, date
from pathlib import Path
from urllib.parse import parse_qs
from zoneinfo import ZoneInfo
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, Response, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT=Path(__file__).parent
DB=Path(os.getenv('COACH_DB', ROOT/'data'/'sandbox.sqlite3'))
MODE=os.getenv('APP_ENV','sandbox')
TZ=ZoneInfo('America/New_York')
STAGES=['new','contacted','discovery_booked','discovery_completed','offer_sent','converted','closed_lost','referred_out','unsubscribed']
INTERESTS=['Professional goal planning','Career planning','Project accountability','Educational workshop']
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')
j=Environment(loader=FileSystemLoader(ROOT/'templates'),autoescape=select_autoescape(['html']))
j.filters['money']=lambda x:f'${(x or 0)/100:,.2f}'
j.filters['local']=lambda x:datetime.fromisoformat(x).astimezone(TZ).strftime('%a %b %d · %I:%M %p ET')

def fail(status,msg): raise HTTPException(status,msg)
@contextmanager
def db(write=False):
    DB.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB,timeout=10,isolation_level=None);c.row_factory=sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON');c.execute('PRAGMA busy_timeout=10000')
    try:
        if write:c.execute('BEGIN IMMEDIATE')
        yield c
        if write:c.commit()
    except BaseException:
        if write:c.rollback()
        raise
    finally:c.close()

def allrows(c,sql,*args):return c.execute(sql,args).fetchall()
def one(c,sql,*args):return c.execute(sql,args).fetchone()
def scalar(c,sql,*args):return c.execute(sql,args).fetchone()[0] or 0
def setting(c,key,default=''):
    r=one(c,'SELECT value FROM settings WHERE key=?',key);return r[0] if r else default
def setval(c,k,v):c.execute('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(k,v))
def password(p):
    salt=secrets.token_hex(16);return salt+':'+hashlib.scrypt(p.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()
def verify(p,stored):
    try:
        salt,hash_=stored.split(':');return hmac.compare_digest(hash_,hashlib.scrypt(p.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex())
    except (ValueError,TypeError):return False

def init(seed=False):
    if MODE!='sandbox':raise RuntimeError('Non-sandbox mode is intentionally unavailable.')
    import operations
    operations.assert_offline(__import__('sys').modules[__name__])
    with db() as c:
        c.executescript((ROOT/'schema.sql').read_text())
        if not any(r[1]=='closed' for r in c.execute('PRAGMA table_info(slots)')):c.execute('ALTER TABLE slots ADD COLUMN closed INTEGER NOT NULL DEFAULT 0 CHECK(closed IN (0,1))')
        import business
        business.migrate(__import__('sys').modules[__name__],c)
        import companion
        companion.migrate(__import__('sys').modules[__name__],c)
        engagement.migrate(__import__('sys').modules[__name__],c)
        import stripe_intake
        c.executescript(stripe_intake.SCHEMA)
        import stripe_membership
        c.executescript(stripe_membership.SCHEMA)
        import security
        c.executescript(security.SCHEMA)
        import delivery
        c.executescript(delivery.SCHEMA)
        import sessions_video,acquisition
        c.executescript(sessions_video.SCHEMA)
        c.executescript(acquisition.SCHEMA)
        import media_library
        c.executescript(media_library.SCHEMA)
        c.executescript(operations.SCHEMA)
        if not any(r[1]=='cancel_requested' for r in c.execute('PRAGMA table_info(stripe_intake_orders)')):c.execute('ALTER TABLE stripe_intake_orders ADD COLUMN cancel_requested INTEGER NOT NULL DEFAULT 0')
    creds={}
    with db(True) as c:
        if not setting(c,'brand'):setval(c,'brand','Northstar Studio • Demo')
        if not setting(c,'webhook_key'):setval(c,'webhook_key',secrets.token_hex(32))
        if not one(c,'SELECT 1 FROM agreements'):
            body='SYNTHETIC DEMO ONLY. Educational planning and accountability; no psychological or healthcare services. No real payments or appointments. Do not enter sensitive information. This is not an approved contract.'
            c.execute('INSERT INTO agreements VALUES(1,?,?)',(body,hashlib.sha256(body.encode()).hexdigest()))
        if seed and not one(c,'SELECT 1 FROM users'):
            for role,email,name in [('owner','owner@example.test','Studio Owner'),('client','client@example.test','Demo Client'),('client','other@example.test','Second Client')]:
                p=secrets.token_urlsafe(15);creds[email]=p
                c.execute('INSERT INTO users(email,name,password,role) VALUES(?,?,?,?)',(email,name,password(p),role))
            c.executemany('INSERT INTO programs(name,description,price,credits,cadence) VALUES(?,?,?,?,?)',[
                ('Founding package','Four structured goal-planning sessions. Candidate service — legal review required.',45000,4,'monthly'),('Professional growth','Four planning and accountability sessions. Candidate service.',65000,4,'monthly'),('12-week program','Twelve structured project planning sessions. Candidate service.',135000,12,'one-time')])
            c.execute('INSERT INTO resources(title,body) VALUES(?,?)',('Weekly project planner','Choose one objective. Define the next three tasks, their deadlines, and a way to measure completion. Review at the end of the week.'))
            c.execute("INSERT INTO leads(name,email,region,interest,source,marketing) VALUES('Sample Lead','lead@example.test','NY','Career planning','Referral',1)")
            now=datetime.now(TZ).replace(hour=10,minute=0,second=0,microsecond=0)
            for i in range(1,15):
                for hour,kind in [(10,'discovery'),(13,'session'),(14,'session')]:
                    t=(now+timedelta(days=i)).replace(hour=hour);s=t.astimezone(timezone.utc);e=s+timedelta(minutes=30 if kind=='discovery' else 60)
                    c.execute('INSERT INTO slots(starts,ends,kind) VALUES(?,?,?)',(s.isoformat(),e.isoformat(),kind))
    return creds

@app.middleware('http')
async def guard(req,call_next):
    host=req.headers.get('host','')
    peer=req.client.host if req.client else ''
    # TestClient is an in-process ASGI fixture; no network client can use its peer name.
    local_peer=peer in ('127.0.0.1','::1') and bool(re.fullmatch(r'(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?',host))
    test_peer=peer=='testclient' and host=='testserver'
    if MODE!='sandbox':r=PlainTextResponse('Locked: production mode has not been implemented or approved.',503)
    elif not (local_peer or test_peer):r=PlainTextResponse('Loopback sandbox only.',403)
    else:
        import operations
        try:operations.assert_offline(__import__('sys').modules[__name__])
        except RuntimeError:r=PlainTextResponse('Restored drill database: disable external provider modes.',503)
        else:r=await call_next(req)
    for k,v in {'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Referrer-Policy':'no-referrer','X-Robots-Tag':'noindex, nofollow','Permissions-Policy':'camera=(), geolocation=(), microphone=(self)','Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"}.items():r.headers[k]=v
    return r

def identity(c,req):
    token=req.cookies.get('session','');return one(c,'SELECT u.*,s.csrf FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>?',hashlib.sha256(token.encode()).hexdigest(),int(time.time())) if token else None
def auth(c,req,role=None):
    u=identity(c,req)
    if not u:fail(401,'Sign in required.')
    if role and u['role']!=role:fail(403,'Access denied.')
    return u

def page(req,c,template,**ctx):
    u=identity(c,req);csrf=u['csrf'] if u else req.cookies.get('anon_csrf') or secrets.token_urlsafe(24)
    r=HTMLResponse(j.get_template(template).render(user=u,csrf=csrf,brand=setting(c,'brand'),msg=req.query_params.get('msg','')[:150],**ctx))
    if not u:r.set_cookie('anon_csrf',csrf,httponly=True,samesite='strict',max_age=7200)
    return r

def redirect(url,msg=''):
    from urllib.parse import quote
    return RedirectResponse(url+('?msg='+quote(msg) if msg else ''),303)

def audit(c,u,action,entity):c.execute('INSERT INTO audit(actor,action,entity) VALUES(?,?,?)',(u['id'] if u else None,action,str(entity)))
def job(c,email,kind,body,key,marketing=0):c.execute('INSERT OR IGNORE INTO outbox(recipient,kind,body,event_key,marketing) VALUES(?,?,?,?,?)',(email,kind,body,key,marketing))
def money(v):
    from decimal import Decimal,InvalidOperation
    try:
        d=Decimal(v); cents=d*100
        if not d.is_finite() or d<=0 or d>1000000 or cents!=cents.to_integral_value():raise ValueError()
        return int(cents)
    except (InvalidOperation,ValueError):fail(400,'Enter a valid positive amount with at most two decimals.')
def integer(v,low=1,high=1000000):
    try:n=int(v)
    except (ValueError,TypeError):fail(400,'Invalid number.')
    if not low<=n<=high:fail(400,'Number out of range.')
    return n

def text(v,maxlen=200):
    v=v.strip()
    if not v or len(v)>maxlen:fail(400,'Missing or oversized field.')
    return v

def email(v):
    v=v.lower().strip()
    if len(v)>254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',v):fail(400,'Invalid email.')
    if not v.endswith('@example.test'):fail(400,'Sandbox uses only synthetic @example.test email addresses.')
    return v

def getrow(c,table,id):
    # table names are fixed internal literals; IDs validated.
    r=one(c,f'SELECT * FROM {table} WHERE id=?',id)
    if not r:fail(404,'Record not found.')
    return r

def balance(c,pid):
    p=getrow(c,'purchases',pid)
    return max(0,p['credits']-scalar(c,"SELECT COUNT(*) FROM appointments WHERE purchase_id=? AND status!='cancelled'",pid)) if p['status']=='paid' else 0

def open_slots(c,kind):
    import stripe_intake
    return [s for s in allrows(c,"SELECT s.* FROM slots s WHERE s.closed=0 AND kind=? AND starts>? AND NOT EXISTS(SELECT 1 FROM appointments a JOIN slots b ON b.id=a.slot_id WHERE a.status!='cancelled' AND b.starts<s.ends AND b.ends>s.starts) ORDER BY starts",kind,datetime.now(timezone.utc).isoformat()) if not stripe_intake.hold_conflict(c,s)]

def book(c,slot_id,u=None,lead=None,purchase=None):
    s=getrow(c,'slots',slot_id)
    if s['closed'] or s['starts']<=datetime.now(timezone.utc).isoformat():fail(409,'Slot is closed or has passed.')
    if s['kind']!=('session' if u else 'discovery'):fail(400,'Wrong slot type.')
    if one(c,"SELECT 1 FROM appointments WHERE slot_id=? AND status!='cancelled'",slot_id):fail(409,'That slot is no longer available.')
    import stripe_intake
    if stripe_intake.hold_conflict(c,s):fail(409,'Slot held for test checkout.')
    # Prevent overlap even across different slot kinds.
    if one(c,"SELECT 1 FROM appointments a JOIN slots s ON s.id=a.slot_id WHERE a.status!='cancelled' AND s.starts<? AND s.ends>?",s['ends'],s['starts']):fail(409,'Schedule conflict.')
    if u:
        if not one(c,'SELECT 1 FROM acceptances WHERE user_id=? AND version=(SELECT MAX(version) FROM agreements)',u['id']):fail(403,'Accept the current agreement first.')
        p=getrow(c,'purchases',purchase)
        if p['user_id']!=u['id'] or not balance(c,purchase):fail(403,'No available credits.')
    else:
        if one(c,"SELECT 1 FROM appointments WHERE lead_id=? AND status='booked'",lead['id']):fail(409,'Lead already has a booking.')
    aid=c.execute("INSERT INTO appointments(user_id,lead_id,slot_id,purchase_id,status) VALUES(?,?,?,?,'booked')",(u['id'] if u else None,lead['id'] if lead else None,slot_id,purchase)).lastrowid
    job(c,(u or lead)['email'],'appointment','A synthetic appointment was scheduled.',f'appointment:{aid}')
    if lead:c.execute("UPDATE leads SET stage='discovery_booked' WHERE id=?",(lead['id'],))
    return aid

def payment_event(c,checkout_id,signature):
    expected=hmac.new(setting(c,'webhook_key').encode(),checkout_id.encode(),hashlib.sha256).hexdigest()
    if not token_equal(signature,expected):fail(403,'Invalid sandbox event signature.')
    order=one(c,'SELECT * FROM checkouts WHERE id=?',checkout_id)
    if not order:fail(404,'Checkout missing.')
    existing=one(c,'SELECT id FROM purchases WHERE event_id=?',checkout_id)
    if existing:return existing['id']
    if time.time()-order['created']>1800:fail(409,'Checkout expired.')
    program=getrow(c,'programs',order['program_id']);u=getrow(c,'users',order['user_id'])
    if not program['active'] or program['version']!=order['version'] or u['region']!='NY':fail(403,'Offer unavailable or region not permitted.')
    if program['cadence']=='monthly' and one(c,"SELECT 1 FROM subscriptions WHERE user_id=? AND program_id=? AND status IN ('active','past_due')",u['id'],program['id']):fail(409,'A simulated subscription already exists for this offer.')
    pid=c.execute("INSERT INTO purchases(user_id,program_id,amount,credits,status,event_id) VALUES(?,?,?,?,'paid',?)",(u['id'],program['id'],order['amount'],order['credits'],checkout_id)).lastrowid
    if program['cadence']=='monthly':
        sid=c.execute("INSERT INTO subscriptions(user_id,program_id,amount,credits,status) VALUES(?,?,?,?,'active')",(u['id'],program['id'],order['amount'],order['credits'])).lastrowid
        c.execute('INSERT INTO subscription_cycles VALUES(?,?,?)',(sid,1,pid))
    c.execute("UPDATE leads SET stage='converted' WHERE email=?",(u['email'],))
    job(c,u['email'],'onboarding','Synthetic payment confirmed; review your agreement.',f'purchase:{pid}')
    audit(c,u,'mock_payment_confirmed',pid);return pid

def metrics(c):
    gross=scalar(c,'SELECT SUM(amount) FROM purchases WHERE status IN (\'paid\',\'refunded\')');refund=scalar(c,"SELECT SUM(amount) FROM purchases WHERE status='refunded'");expense=scalar(c,'SELECT SUM(amount) FROM expenses');leads=scalar(c,'SELECT COUNT(*) FROM leads');converted=scalar(c,"SELECT COUNT(*) FROM leads WHERE stage='converted'")
    return dict(mrr=scalar(c,"SELECT SUM(amount) FROM subscriptions WHERE status='active'"),gross=gross,refund=refund,expense=expense,net=gross-refund-expense,leads=leads,converted=converted,clients=scalar(c,"SELECT COUNT(DISTINCT user_id) FROM purchases WHERE status='paid'"),booked=scalar(c,"SELECT COUNT(*) FROM appointments WHERE status='booked'"))

@app.get('/health')
def health():return {'status':'ok','mode':'sandbox','live':False}
@app.get('/')
def home(req:Request):
    with db() as c:return page(req,c,'home.html',programs=allrows(c,'SELECT * FROM programs WHERE active=1'),interests=INTERESTS)
@app.get('/login')
def login(req:Request):
    with db() as c:return page(req,c,'login.html')
@app.get('/owner')
def owner(req:Request):
    with db() as c:
        auth(c,req,'owner');tab=req.query_params.get('tab','overview');q=req.query_params.get('q','')[:120]
        if tab not in ['overview','leads','calendar','clients','programs','resources','finance','automation','settings']:tab='overview'
        return page(req,c,'owner.html',tab=tab,m=metrics(c),stages=STAGES,interests=INTERESTS,leads=allrows(c,'SELECT * FROM leads WHERE name LIKE ? OR email LIKE ? ORDER BY id DESC','%'+q+'%','%'+q+'%'),q=q,slots=open_slots(c,'discovery'),session_slots=open_slots(c,'session'),appointments=allrows(c,'SELECT a.*,s.starts,s.ends,COALESCE(u.name,l.name) AS name FROM appointments a JOIN slots s ON s.id=a.slot_id LEFT JOIN users u ON u.id=a.user_id LEFT JOIN leads l ON l.id=a.lead_id ORDER BY s.starts'),clients=allrows(c,"SELECT * FROM users WHERE role='client'"),purchases=allrows(c,'SELECT p.*,u.name,pr.name AS program FROM purchases p JOIN users u ON u.id=p.user_id JOIN programs pr ON pr.id=p.program_id ORDER BY p.id DESC'),subscriptions=allrows(c,'SELECT s.*,u.name AS client_name,p.name AS program FROM subscriptions s JOIN users u ON u.id=s.user_id JOIN programs p ON p.id=s.program_id ORDER BY s.id DESC'),balance=lambda x:balance(c,x),programs=allrows(c,'SELECT * FROM programs'),resources=allrows(c,'SELECT * FROM resources'),tasks=allrows(c,'SELECT t.*,COALESCE(u.name,l.name,\'Owner\') AS name FROM tasks t LEFT JOIN users u ON u.id=t.user_id LEFT JOIN leads l ON l.id=t.lead_id ORDER BY t.done,t.id DESC'),expenses=allrows(c,'SELECT * FROM expenses ORDER BY day DESC'),jobs=allrows(c,'SELECT * FROM outbox ORDER BY id DESC LIMIT 200'),privacy=allrows(c,'SELECT p.*,u.name FROM privacy p JOIN users u ON u.id=p.user_id ORDER BY p.id DESC'),events=allrows(c,'SELECT * FROM audit ORDER BY id DESC LIMIT 100'),agreement=one(c,'SELECT * FROM agreements ORDER BY version DESC LIMIT 1'))
@app.get('/portal')
def portal(req:Request):
    with db() as c:
        u=auth(c,req,'client');uid=u['id'];purchases=allrows(c,'SELECT p.*,pr.name AS program FROM purchases p JOIN programs pr ON pr.id=p.program_id WHERE user_id=? ORDER BY p.id DESC',uid);agreement=one(c,'SELECT * FROM agreements ORDER BY version DESC LIMIT 1');accepted=bool(one(c,'SELECT 1 FROM acceptances WHERE user_id=? AND version=?',uid,agreement['version']));credits=sum(balance(c,p['id']) for p in purchases)
        return page(req,c,'portal.html',purchases=purchases,subscriptions=allrows(c,'SELECT s.*,p.name AS program FROM subscriptions s JOIN programs p ON p.id=s.program_id WHERE user_id=? ORDER BY s.id DESC',uid),credits=credits,balance=lambda x:balance(c,x),agreement=agreement,accepted=accepted,slots=open_slots(c,'session'),programs=allrows(c,'SELECT * FROM programs WHERE active=1'),appointments=allrows(c,'SELECT a.*,s.starts FROM appointments a JOIN slots s ON s.id=a.slot_id WHERE user_id=? ORDER BY s.starts',uid),resources=allrows(c,'SELECT * FROM resources WHERE active=1') if accepted and any(p['status']=='paid' for p in purchases) else [],tasks=allrows(c,'SELECT * FROM tasks WHERE user_id=? ORDER BY done,id DESC',uid),privacy=allrows(c,'SELECT * FROM privacy WHERE user_id=?',uid))
@app.get('/checkout/{cid}')
def checkout(req:Request,cid:str):
    with db() as c:
        u=auth(c,req,'client');o=one(c,'SELECT ch.*,p.name FROM checkouts ch JOIN programs p ON p.id=ch.program_id WHERE ch.id=? AND ch.user_id=?',cid,u['id'])
        if not o:fail(404,'Checkout missing.')
        return page(req,c,'checkout.html',order=o)
@app.get('/worksheet')
def worksheet():return PlainTextResponse('WEEKLY PROJECT PLANNER\n\nObjective:\nSuccess measure:\nThree next actions and deadlines:\n1.\n2.\n3.\nWeekly review:\n',headers={'Content-Disposition':'attachment; filename="weekly-planner.txt"'})
@app.get('/owner/export')
def export(req:Request):
    with db() as c:
        auth(c,req,'owner');buf=io.StringIO();w=csv.writer(buf);w.writerow(['name','email','interest','stage','source']);
        for r in allrows(c,'SELECT name,email,interest,stage,source FROM leads'):w.writerow([("'"+v if v and v[0] in '=+-@\t\r\n' else v) for v in r])
        return Response(buf.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="synthetic-leads.csv"'})
@app.get('/portal/calendar/{aid}')
def calendar(req:Request,aid:int):
    with db() as c:
        u=auth(c,req,'client');a=one(c,"SELECT a.id,s.starts,s.ends FROM appointments a JOIN slots s ON s.id=a.slot_id WHERE a.id=? AND a.user_id=? AND a.status='booked'",aid,u['id'])
        if not a:fail(404,'Appointment unavailable.')
        stamp=lambda v:datetime.fromisoformat(v).strftime('%Y%m%dT%H%M%SZ')
        return Response('\r\n'.join(['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//Coaching OS//Sandbox//EN','BEGIN:VEVENT',f'UID:sandbox-{aid}@example.test',f'DTSTAMP:{datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")}',f'DTSTART:{stamp(a["starts"])}',f'DTEND:{stamp(a["ends"])}','SUMMARY:Synthetic coaching demo appointment','END:VEVENT','END:VCALENDAR','']),media_type='text/calendar',headers={'Content-Disposition':'attachment; filename="demo-appointment.ics"'})

@app.post('/action/{action}')
async def mutate(req:Request,action:str):
    if req.headers.get('origin') and req.headers['origin']!=str(req.base_url).rstrip('/'):fail(403,'Invalid origin.')
    raw=await bounded_body(req,16384)
    if not req.headers.get('content-type','').startswith('application/x-www-form-urlencoded'):fail(415,'Invalid form.')
    try:f={k:v[-1] for k,v in parse_qs(raw.decode('utf-8'),keep_blank_values=True,max_num_fields=60).items()}
    except (ValueError,UnicodeError):fail(400,'Invalid form.')
    g=lambda k,d='':f.get(k,d);id_=lambda k='id':integer(g(k))
    with db(True) as c:
        u=identity(c,req);csrf=u['csrf'] if u else req.cookies.get('anon_csrf','')
        if not csrf or not token_equal(csrf,g('csrf')):fail(403,'Invalid CSRF token.')
        # Local fixed-window abuse guard. Failed credentials are committed deliberately.
        if action=='login':
            key='login:'+str(req.client.host if req.client else 'local');bucket=int(time.time())//300
            r=one(c,'SELECT * FROM rate_limits WHERE key=?',key);count=r['count']+1 if r and r['bucket']==bucket else 1
            c.execute('INSERT INTO rate_limits VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET count=excluded.count,bucket=excluded.bucket',(key,count,bucket))
            if count>30:return PlainTextResponse('Too many attempts.',429)
            acct=one(c,'SELECT * FROM users WHERE email=?',g('email').strip().lower());p=g('password')
            if not acct or len(p)>256 or not verify(p,acct['password']):return PlainTextResponse('Invalid credentials.',401)
            m=one(c,'SELECT active FROM mfa WHERE user_id=?',acct['id'])
            if m and m['active'] and not security.check(__import__('sys').modules[__name__],c,acct['id'],g('code')):return PlainTextResponse('Invalid credentials or second factor.',401)
            token=secrets.token_urlsafe(32);c.execute('INSERT INTO sessions VALUES(?,?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),acct['id'],secrets.token_urlsafe(24),int(time.time())+8*3600));r=redirect('/owner' if acct['role']=='owner' else '/portal');r.set_cookie('session',token,httponly=True,samesite='strict',max_age=8*3600);r.delete_cookie('anon_csrf');return r
        if action=='logout':
            auth(c,req);c.execute('DELETE FROM sessions WHERE token=?',(hashlib.sha256(req.cookies['session'].encode()).hexdigest(),));r=redirect('/');r.delete_cookie('session');return r
        if action=='lead':
            if g('adult')!='yes' or g('region')!='NY' or g('interest') not in INTERESTS:fail(400,'Adult NY sandbox inquiries only.')
            key='lead:'+str(req.client.host if req.client else 'local');bucket=int(time.time())//300
            r=one(c,'SELECT * FROM rate_limits WHERE key=?',key);count=r['count']+1 if r and r['bucket']==bucket else 1
            c.execute('INSERT INTO rate_limits VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET count=excluded.count,bucket=excluded.bucket',(key,count,bucket))
            if count>30:return PlainTextResponse('Too many inquiries.',429)
            e=email(g('email'));name=text(g('name'),80);consent=int(g('marketing')=='yes' and not one(c,'SELECT 1 FROM suppression WHERE email=?',e));source=g('source','Website')
            if source not in ['Website','Referral','LinkedIn','Workshop','Other']:fail(400,'Invalid source.')
            if not one(c,'SELECT 1 FROM leads WHERE email=?',e):
                lid=c.execute('INSERT INTO leads(name,email,region,interest,source,marketing) VALUES(?,?,?,?,?,?)',(name,e,'NY',g('interest'),source,consent)).lastrowid
                job(c,e,'lead_ack','Synthetic inquiry received.',f'lead:{lid}');job(c,'owner@example.test','owner_notice','New synthetic inquiry.',f'lead_owner:{lid}')
            return redirect('/','Demo inquiry received.')
        client_actions={'buy','pay','accept','book','cancel','task_add','task_done','optout','privacy','password','subscription_cancel'}
        owner_actions={'stage','discovery','slot','slot_remove','complete','owner_cancel','program_add','program_edit','resource','resource_toggle','assign_task','owner_task_done','expense','refund','run_jobs','queue_marketing','agreement','brand','privacy_done','client_add','approval','owner_optout','renew','renew_fail'}
        if action not in client_actions|owner_actions:fail(404,'Unknown action.')
        u=auth(c,req,'client' if action in client_actions else 'owner');uid=u['id'];target='/portal' if action in client_actions else '/owner?tab='+{'stage':'leads','discovery':'leads','owner_optout':'leads','slot':'calendar','slot_remove':'calendar','complete':'calendar','owner_cancel':'calendar','program_add':'programs','program_edit':'programs','resource':'resources','resource_toggle':'resources','assign_task':'clients','owner_task_done':'overview','expense':'finance','refund':'finance','run_jobs':'automation','queue_marketing':'automation','agreement':'settings','brand':'settings','privacy_done':'settings','client_add':'clients','approval':'settings','renew':'finance','renew_fail':'finance'}[action]
        if action=='buy':
            p=getrow(c,'programs',id_());
            if not p['active'] or u['region']!='NY':fail(403,'Offer unavailable.')
            cid=secrets.token_urlsafe(24);c.execute('INSERT INTO checkouts VALUES(?,?,?,?,?,?,?)',(cid,uid,p['id'],p['version'],p['price'],p['credits'],int(time.time())));return redirect('/checkout/'+cid)
        elif action=='pay':
            cid=g('checkout');o=one(c,'SELECT * FROM checkouts WHERE id=? AND user_id=?',cid,uid)
            if not o:fail(404,'Checkout not found.')
            payment_event(c,cid,hmac.new(setting(c,'webhook_key').encode(),cid.encode(),hashlib.sha256).hexdigest())
        elif action=='accept':
            ver=id_('version');a=one(c,'SELECT * FROM agreements ORDER BY version DESC LIMIT 1')
            if ver!=a['version'] or g('hash')!=a['hash'] or g('accept')!='yes':fail(409,'Review the current agreement.')
            c.execute('INSERT OR IGNORE INTO acceptances(user_id,version) VALUES(?,?)',(uid,ver))
        elif action=='book':book(c,id_('slot'),u=u,purchase=id_('purchase'))
        elif action in ('cancel','owner_cancel','complete'):
            a=getrow(c,'appointments',id_())
            if action=='cancel' and a['user_id']!=uid:fail(404,'Appointment not found.')
            if a['status']!='booked':fail(409,'Appointment is not booked.')
            if action=='complete' and one(c,'SELECT 1 FROM companion_intakes WHERE appointment_id=?',a['id']):fail(409,'Complete companion intake through its attendance workflow.')
            c.execute('UPDATE appointments SET status=? WHERE id=?',('completed' if action=='complete' else 'cancelled',a['id']))
            if action!='complete':
                import onboarding
                onboarding.refund(c,a['id'])
            if action=='complete' and a['lead_id']:
                c.execute("UPDATE leads SET stage='discovery_completed' WHERE id=?",(a['lead_id'],));c.execute('INSERT INTO tasks(lead_id,title) VALUES(?,?)',(a['lead_id'],'Follow up on discovery session'))
        elif action in ('task_add','assign_task'):
            owner_id=uid if action=='task_add' else id_('user')
            if getrow(c,'users',owner_id)['role']!='client':fail(400,'Client required.')
            c.execute('INSERT INTO tasks(user_id,title) VALUES(?,?)',(owner_id,text(g('title'),120)))
        elif action in ('task_done','owner_task_done'):
            t=getrow(c,'tasks',id_());
            if action=='task_done' and t['user_id']!=uid:fail(404,'Task not found.')
            c.execute('UPDATE tasks SET done=1-done WHERE id=?',(t['id'],))
        elif action in ('optout','owner_optout'):
            e=u['email'] if action=='optout' else getrow(c,'leads',id_())['email'];c.execute('INSERT OR IGNORE INTO suppression(email) VALUES(?)',(e,));c.execute('UPDATE users SET marketing=0 WHERE email=?',(e,));c.execute('UPDATE leads SET marketing=0 WHERE email=?',(e,));c.execute("UPDATE outbox SET status='suppressed' WHERE recipient=? AND marketing=1 AND status='queued'",(e,))
        elif action=='privacy':
            if g('kind') not in ['export','closure']:fail(400,'Invalid request type.')
            c.execute('INSERT INTO privacy(user_id,kind) VALUES(?,?)',(uid,g('kind')))
        elif action=='password':
            if not verify(g('current'),u['password']) or not 12<=len(g('new'))<=128:fail(400,'Current password or new password invalid.')
            c.execute('UPDATE users SET password=? WHERE id=?',(password(g('new')),uid));c.execute('DELETE FROM sessions WHERE user_id=?',(uid,));r=redirect('/login');r.delete_cookie('session');return r
        elif action=='stage':
            if g('stage') not in STAGES:fail(400,'Invalid stage.')
            c.execute('UPDATE leads SET stage=? WHERE id=?',(g('stage'),getrow(c,'leads',id_())['id']))
        elif action=='discovery':book(c,id_('slot'),lead=getrow(c,'leads',id_('lead')))
        elif action=='slot':
            import availability
            try:created=availability.add(c,g('starts'),g('kind'),g('weeks','1'),TZ,datetime.now(timezone.utc))
            except availability.Conflict as e:fail(409,str(e))
            except ValueError as e:fail(400,str(e))
            audit(c,u,'availability_added',created)
        elif action=='slot_remove':
            import availability
            try:availability.remove(c,id_('id'),datetime.now(timezone.utc))
            except availability.Conflict as e:fail(409,str(e))
            except ValueError as e:fail(404,str(e))
        elif action in ('program_add','program_edit'):
            name=text(g('name'),80);desc=text(g('description'),500);price=money(g('price'));credits=integer(g('credits'),1,100);cadence=g('cadence');active=int(g('active')=='yes')
            if cadence not in ['monthly','one-time']:fail(400,'Invalid cadence.')
            if action=='program_add':c.execute('INSERT INTO programs(name,description,price,credits,cadence,active) VALUES(?,?,?,?,?,?)',(name,desc,price,credits,cadence,active))
            else:c.execute('UPDATE programs SET name=?,description=?,price=?,credits=?,cadence=?,active=?,version=version+1 WHERE id=?',(name,desc,price,credits,cadence,active,id_()))
        elif action=='resource':c.execute('INSERT INTO resources(title,body) VALUES(?,?)',(text(g('title'),100),text(g('body'),4000)))
        elif action=='resource_toggle':c.execute('UPDATE resources SET active=1-active WHERE id=?',(id_(),))
        elif action=='expense':
            try:d=date.fromisoformat(g('day')).isoformat()
            except ValueError:fail(400,'Invalid expense date.')
            c.execute('INSERT INTO expenses(category,amount,day) VALUES(?,?,?)',(text(g('category'),80),money(g('amount')),d))
        elif action in ('subscription_cancel','renew','renew_fail'):
            sub=getrow(c,'subscriptions',id_());sub_id=sub['id']
            if action=='subscription_cancel':
                if sub['user_id']!=uid:fail(404,'Subscription not found.')
                if sub['status']=='cancelled':fail(409,'Already cancelled.')
                c.execute("UPDATE subscriptions SET status='cancelled' WHERE id=?",(sub_id,))
            else:
                if sub['status']=='cancelled':fail(409,'Subscription cancelled.')
                expected=integer(g('cycle'),1,1000000)
                if expected!=sub['cycle']:fail(409,'Stale cycle; refresh before retrying.')
                if action=='renew_fail':
                    c.execute("UPDATE subscriptions SET status='past_due' WHERE id=?",(sub_id,));e=getrow(c,'users',sub['user_id'])['email'];job(c,e,'billing','Synthetic renewal failed. No new credits issued.',f'renew_fail:{sub_id}:{expected}')
                else:
                    if getrow(c,'users',sub['user_id'])['region']!='NY' or not getrow(c,'programs',sub['program_id'])['active']:fail(403,'Offer unavailable.')
                    cycle=expected+1;event=f'subscription:{sub_id}:{cycle}'
                    pid=c.execute("INSERT INTO purchases(user_id,program_id,amount,credits,status,event_id) VALUES(?,?,?,?,'paid',?)",(sub['user_id'],sub['program_id'],sub['amount'],sub['credits'],event)).lastrowid
                    c.execute('INSERT INTO subscription_cycles VALUES(?,?,?)',(sub_id,cycle,pid));c.execute("UPDATE subscriptions SET cycle=?,status='active' WHERE id=?",(cycle,sub_id));job(c,getrow(c,'users',sub['user_id'])['email'],'renewal','Synthetic renewal recorded and credits granted.',event)
        elif action=='refund':
            p=getrow(c,'purchases',id_());
            if p['status']!='paid':fail(409,'Not refundable.')
            c.execute("UPDATE purchases SET status='refunded' WHERE id=?",(p['id'],));c.execute("UPDATE appointments SET status='cancelled' WHERE purchase_id=? AND status='booked'",(p['id'],));job(c,getrow(c,'users',p['user_id'])['email'],'refund','Synthetic refund recorded.',f'refund:{p["id"]}')
        elif action=='run_jobs':
            for row in allrows(c,"SELECT * FROM outbox WHERE status='queued' LIMIT 100"):
                permitted=not row['marketing'] or (not one(c,'SELECT 1 FROM suppression WHERE email=?',row['recipient']) and bool(one(c,'SELECT 1 FROM leads WHERE email=? AND marketing=1',row['recipient']) or one(c,'SELECT 1 FROM users WHERE email=? AND marketing=1',row['recipient'])))
                permitted=permitted and engagement.reminder_allowed(__import__('sys').modules[__name__],c,row,datetime.now(timezone.utc))
                c.execute('UPDATE outbox SET status=? WHERE id=?',('simulated' if permitted else 'suppressed',row['id']))
        elif action=='queue_marketing':
            batch=secrets.token_hex(8)
            for l in allrows(c,'SELECT email FROM leads WHERE marketing=1'):
                job(c,l['email'],'marketing','Synthetic educational newsletter preview.',f'marketing:{batch}:{l["email"]}',1)
        elif action=='agreement':
            body=text(g('body'),5000);ver=scalar(c,'SELECT MAX(version) FROM agreements')+1;c.execute('INSERT INTO agreements VALUES(?,?,?)',(ver,body,hashlib.sha256(body.encode()).hexdigest()))
        elif action=='brand':setval(c,'brand',text(g('brand'),80))
        elif action=='privacy_done':c.execute("UPDATE privacy SET status='reviewed' WHERE id=?",(id_(),))
        elif action=='client_add':
            e=email(g('email'));p=g('password');
            if len(p)<12 or len(p)>128:fail(400,'Use a temporary password of 12–128 characters.')
            if one(c,'SELECT 1 FROM users WHERE email=?',e):fail(409,'Account already exists.')
            c.execute("INSERT INTO users(email,name,password,role) VALUES(?,?,?,'client')",(e,text(g('name'),80),password(p)))
        elif action=='approval':
            p=getrow(c,'programs',id_('program'));evidence=text(g('evidence'),400)
            # Evidence is recorded, never enables production. Do not enter client data.
            c.execute('INSERT INTO approvals(program_id,version,agreement_version,region,evidence) VALUES(?,?,?,?,?)',(p['id'],p['version'],scalar(c,'SELECT MAX(version) FROM agreements'),'NY',evidence))
        audit(c,u,action,'record updated')
        return redirect(target)

import business
business.register(__import__('sys').modules[__name__])
import companion
companion.register(__import__('sys').modules[__name__])
import onboarding
onboarding.register(__import__('sys').modules[__name__])
import engagement
engagement.register(__import__('sys').modules[__name__])
import stripe_intake
stripe_intake.register(__import__('sys').modules[__name__])
import stripe_membership
stripe_membership.register(__import__('sys').modules[__name__])

import security
security.register(__import__('sys').modules[__name__])
import delivery
delivery.register(__import__('sys').modules[__name__])
import sessions_video,acquisition
sessions_video.register(__import__('sys').modules[__name__])
acquisition.register(__import__('sys').modules[__name__])
import analytics
analytics.register(__import__('sys').modules[__name__])
import owner_assistant
owner_assistant.register(__import__('sys').modules[__name__])
import media_library
media_library.register(__import__('sys').modules[__name__])

import operations
operations.register(__import__('sys').modules[__name__])

@app.get('/worker.js')
def worker_script():
    return Response((ROOT/'static'/'worker.js').read_text(),media_type='application/javascript',headers={'Service-Worker-Allowed':'/','Cache-Control':'no-store'})

if __name__=='__main__':
    import argparse,uvicorn
    p=argparse.ArgumentParser();p.add_argument('command',choices=['init','run','tick','backup','verify-backup','restore-backup']);p.add_argument('--port',type=int,default=8000);p.add_argument('--file');p.add_argument('--destination');a=p.parse_args()
    if a.command in ('backup','verify-backup','restore-backup'):
        import json
        if not a.file:p.error('--file required')
        try:print(json.dumps(operations.cli(a.command,DB,a.file,a.destination),sort_keys=True))
        except (ValueError,OSError,sqlite3.DatabaseError) as e:raise SystemExit(str(e))
        raise SystemExit(0)
    if a.command=='tick':
        import json
        if not DB.is_file():raise SystemExit('Initialize a synthetic database first.')
        init(seed=False)
        billing_result=stripe_membership.tick(__import__('sys').modules[__name__])
        with db(True) as c:
            import intelligence
            intelligence.prune(c,int(time.time()))
            result=business.process(__import__('sys').modules[__name__],c)
        result['stripe_membership']=billing_result
        print(json.dumps(result,sort_keys=True))
        raise SystemExit(0)
    creds=init(seed=True)
    for e,pw in creds.items():print(f'{e}  {pw}',flush=True)
    if creds:print('Save these local synthetic credentials. They are printed once.',flush=True)
    if a.command=='run':uvicorn.run(app,host='127.0.0.1',port=a.port,access_log=False,proxy_headers=False,limit_concurrency=32,timeout_keep_alive=5)
