"""Explicit test sink, never forwards customer addresses or message bodies."""
from request_security import bounded_body, token_equal
import os, time, secrets, re, httpx
from datetime import datetime,timezone
from fastapi import Request
from urllib.parse import parse_qs
import hmac
SCHEMA='''CREATE TABLE IF NOT EXISTS email_trials(id TEXT PRIMARY KEY,outbox_id INTEGER UNIQUE NOT NULL REFERENCES outbox(id),created INTEGER NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,status TEXT NOT NULL DEFAULT 'pending',provider_id TEXT,updated INTEGER NOT NULL);'''
def enabled():return os.getenv('EMAIL_TEST_MODE')=='resend-sink' and bool(os.getenv('RESEND_TEST_KEY','').startswith('re_'))
def send(trial):
    if not enabled():raise ValueError('Test sink disabled.')
    with httpx.Client(timeout=10,follow_redirects=False) as client:
        r=client.post('https://api.resend.com/emails',headers={'Authorization':'Bearer '+os.environ['RESEND_TEST_KEY'],'Idempotency-Key':'coaching-test-'+trial},json={'from':'Coaching OS Demo <onboarding@resend.dev>','to':['delivered@resend.dev'],'subject':'Synthetic delivery test','text':'This is a synthetic Coaching OS email delivery test. No client data is included.'});r.raise_for_status();obj=r.json()
    if not isinstance(obj,dict) or not re.fullmatch(r'[A-Za-z0-9-]{8,80}',str(obj.get('id',''))):raise ValueError('Invalid provider receipt.')
    return obj['id']
def allowed(a,c,r,now):
    import business,engagement
    if r['status']!='simulated' or not r['recipient'].endswith('@example.test') or r['kind'] not in ('appointment_reminder','companion_reminder'):return False
    if r['marketing'] and not business.consent(a,c,r['recipient']):return False
    if not engagement.reminder_allowed(a,c,r,now):return False
    if r['kind']=='appointment_reminder':
        if not re.fullmatch(r'reminder:[0-9]+',r['event_key']):return False
        return bool(a.one(c,"SELECT a.id FROM appointments a JOIN slots s ON s.id=a.slot_id WHERE a.id=? AND a.status='booked' AND s.starts>?",int(r['event_key'].split(':')[1]),now.isoformat()))
    return True

def register(a):
    import asyncio
    @a.app.get('/delivery')
    def view(req:Request):
        with a.db() as c:
            a.auth(c,req,'owner');now=datetime.now(timezone.utc)
            rows=[dict(r) for r in a.allrows(c,"SELECT o.*,t.status trial_status,t.attempts,t.created trial_created FROM outbox o LEFT JOIN email_trials t ON t.outbox_id=o.id WHERE o.status='simulated' AND o.kind IN ('appointment_reminder','companion_reminder') ORDER BY o.id DESC LIMIT 100") if allowed(a,c,r,now)]
            return a.page(req,c,'delivery.html',rows=rows,enabled=enabled(),trials=a.allrows(c,'SELECT id,status,attempts,updated FROM email_trials ORDER BY updated DESC LIMIT 50'))
    @a.app.post('/delivery/send')
    async def deliver(req:Request):
        if req.headers.get('origin') and req.headers['origin']!=str(req.base_url).rstrip('/'):a.fail(403,'Invalid origin.')
        if not req.headers.get('content-type','').startswith('application/x-www-form-urlencoded'):a.fail(415,'Invalid form.')
        raw=await bounded_body(req,2048)
        try:f={k:v[-1] for k,v in parse_qs(raw.decode(),max_num_fields=4).items()}
        except (UnicodeError,ValueError):a.fail(400,'Invalid form.')
        with a.db(True) as c:
            u=a.auth(c,req,'owner')
            if not token_equal(u['csrf'],f.get('csrf','')) or f.get('confirm')!='yes':a.fail(403,'Confirmation required.')
            if not enabled():a.fail(503,'Test sink disabled.')
            oid=a.integer(f.get('id'));r=a.getrow(c,'outbox',oid);now=int(time.time())
            if not allowed(a,c,r,datetime.now(timezone.utc)):a.fail(409,'Reminder no longer eligible.')
            t=a.one(c,'SELECT * FROM email_trials WHERE outbox_id=?',oid)
            if t and (t['status']=='accepted' or t['attempts']>=3 or t['created']+23*3600<=now or (t['status']=='sending' and t['updated']+60>now)):a.fail(409,'Trial already sent, in flight, or retry window closed.')
            tid=t['id'] if t else secrets.token_hex(16)
            if not t:c.execute('INSERT INTO email_trials(id,outbox_id,created,updated) VALUES(?,?,?,?)',(tid,oid,now,now))
            c.execute("UPDATE email_trials SET status='sending',attempts=attempts+1,updated=? WHERE id=?",(now,tid))
        # Fixed test address and static synthetic text only; no user content or address crosses this boundary.
        try:pid=await asyncio.to_thread(send,tid)
        except (ValueError,httpx.HTTPError,TypeError):pid=None
        with a.db(True) as c:
            c.execute('UPDATE email_trials SET status=?,provider_id=?,updated=? WHERE id=?',('accepted' if pid else 'retryable',pid,int(time.time()),tid))
        return a.redirect('/delivery','Test provider accepted the synthetic message.' if pid else 'Test attempt unverified. Retry using the same key.')
