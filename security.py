"""Local TOTP security. Secrets are in the sandbox DB; production needs a vault."""
from request_security import bounded_body, token_equal
from booking_store import BookingStore
from mfa_store import otp, check as check_shared
import time
import account_security
from urllib.parse import parse_qs, quote
from fastapi import Request
SCHEMA='''CREATE TABLE IF NOT EXISTS mfa(user_id INTEGER PRIMARY KEY REFERENCES users(id),secret TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 0,last_step INTEGER NOT NULL DEFAULT -1,created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS mfa_recovery(user_id INTEGER REFERENCES users(id),digest TEXT NOT NULL,PRIMARY KEY(user_id,digest));'''
def check(a,c,uid,code,recovery=True,now=None):
    return check_shared(BookingStore(c,'sqlite'),uid,code,recovery,now)

def rate(a,c,uid):
    k='security:'+str(uid);b=int(time.time())//300;r=a.one(c,'SELECT * FROM rate_limits WHERE key=?',k);n=r['count']+1 if r and r['bucket']==b else 1
    c.execute('INSERT INTO rate_limits VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET count=excluded.count,bucket=excluded.bucket',(k,n,b));return n<=12

def register(a):
    from fastapi.responses import PlainTextResponse
    @a.app.get('/security')
    def view(req:Request):
        with a.db() as c:
            u=a.auth(c,req);m=a.one(c,'SELECT * FROM mfa WHERE user_id=?',u['id']);pending=m and not m['active'] and m['created']>=int(time.time())-600
            return a.page(req,c,'security.html',active=bool(m and m['active']),pending=bool(pending),secret=m['secret'] if pending else None,recovery_count=a.scalar(c,'SELECT COUNT(*) FROM mfa_recovery WHERE user_id=?',u['id']),session_count=a.scalar(c,'SELECT COUNT(*) FROM sessions WHERE user_id=? AND expires>?',u['id'],int(time.time())),codes=[])
    @a.app.post('/security/{action}')
    async def mutate(req:Request,action:str):
        if req.headers.get('origin') and req.headers['origin']!=str(req.base_url).rstrip('/'):a.fail(403,'Invalid origin.')
        if not req.headers.get('content-type','').startswith('application/x-www-form-urlencoded'):a.fail(415,'Invalid form.')
        raw=await bounded_body(req,4096)
        try:f={k:v[-1] for k,v in parse_qs(raw.decode(),max_num_fields=8).items()}
        except (ValueError,UnicodeError):a.fail(400,'Invalid form.')
        with a.db(True) as c:
            u=a.auth(c,req);uid=u['id'];store=BookingStore(c,'sqlite')
            if not token_equal(u['csrf'],f.get('csrf','')):a.fail(403,'Invalid CSRF.')
            if not rate(a,c,uid):return PlainTextResponse('Too many attempts.',429)
            p=f.get('password','')
            if len(p)>128 or not a.verify(p,u['password']):return PlainTextResponse('Invalid credentials.',401)
            token=req.cookies.get('session','');now=int(time.time())
            if action=='start':
                account_security.start(store,uid,token,now)
                return a.redirect('/security')
            if action=='enable':
                codes=account_security.enable(store,uid,token,f.get('code',''),now)
                if codes is None:return PlainTextResponse('Invalid or expired setup code.',401)
                return a.page(req,c,'security.html',active=True,pending=False,codes=codes,recovery_count=8,session_count=1)
            if action in ('disable','revoke'):
                if not account_security.revoke(store,uid,token,f.get('code',''),action,now):return PlainTextResponse('Invalid second factor.',401)
                r=a.redirect('/login');r.delete_cookie('session');return r
            a.fail(404,'Unknown action.')
