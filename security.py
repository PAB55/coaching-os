"""Local TOTP security. Secrets are in the sandbox DB; production needs a vault."""
from request_security import bounded_body, token_equal
import base64, hashlib, hmac, secrets, struct, time
from urllib.parse import parse_qs, quote
from fastapi import Request
SCHEMA='''CREATE TABLE IF NOT EXISTS mfa(user_id INTEGER PRIMARY KEY REFERENCES users(id),secret TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 0,last_step INTEGER NOT NULL DEFAULT -1,created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS mfa_recovery(user_id INTEGER REFERENCES users(id),digest TEXT NOT NULL,PRIMARY KEY(user_id,digest));'''
def otp(secret,step):
    digest=hmac.new(base64.b32decode(secret),struct.pack('>Q',step),hashlib.sha1).digest(); i=digest[-1]&15
    return f'{(int.from_bytes(digest[i:i+4],"big")&0x7fffffff)%1000000:06d}'
def check(a,c,uid,code,recovery=True,now=None):
    r=a.one(c,'SELECT * FROM mfa WHERE user_id=?',uid)
    if not r:return False
    step=int(time.time() if now is None else now)//30
    if len(code)==6 and code.isascii() and code.isdigit():
        for s in (step-1,step,step+1):
            if s>r['last_step'] and hmac.compare_digest(otp(r['secret'],s),code):
                c.execute('UPDATE mfa SET last_step=? WHERE user_id=?',(s,uid));return True
    if recovery and r['active'] and len(code)<=64:
        return c.execute('DELETE FROM mfa_recovery WHERE user_id=? AND digest=?',(uid,hashlib.sha256(code.strip().upper().encode()).hexdigest())).rowcount==1
    return False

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
            u=a.auth(c,req);uid=u['id'];m=a.one(c,'SELECT * FROM mfa WHERE user_id=?',uid)
            if not token_equal(u['csrf'],f.get('csrf','')):a.fail(403,'Invalid CSRF.')
            if not rate(a,c,uid):return PlainTextResponse('Too many attempts.',429)
            p=f.get('password','')
            if len(p)>128 or not a.verify(p,u['password']):return PlainTextResponse('Invalid credentials.',401)
            if action=='start':
                if m and m['active']:a.fail(409,'Already enabled.')
                secret=base64.b32encode(secrets.token_bytes(20)).decode();c.execute('INSERT INTO mfa(user_id,secret,created) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET secret=excluded.secret,created=excluded.created,last_step=-1',(uid,secret,int(time.time())))
            elif action=='enable':
                if not m or m['active'] or m['created']<int(time.time())-600 or not check(a,c,uid,f.get('code',''),False):return PlainTextResponse('Invalid or expired setup code.',401)
                c.execute('UPDATE mfa SET active=1 WHERE user_id=?',(uid,));codes=[secrets.token_hex(12).upper() for _ in range(8)]
                c.executemany('INSERT INTO mfa_recovery VALUES(?,?)',[(uid,hashlib.sha256(x.encode()).hexdigest()) for x in codes]);c.execute('DELETE FROM sessions WHERE user_id=? AND token!=?',(uid,hashlib.sha256(req.cookies['session'].encode()).hexdigest()));c.execute('DELETE FROM companion_connector_tokens WHERE user_id=?',(uid,));a.audit(c,u,'mfa_enabled',uid)
                return a.page(req,c,'security.html',active=True,pending=False,codes=codes,recovery_count=8,session_count=1)
            elif action in ('disable','revoke'):
                if m and m['active'] and not check(a,c,uid,f.get('code','')):return PlainTextResponse('Invalid second factor.',401)
                if action=='disable':
                    c.execute('DELETE FROM mfa_recovery WHERE user_id=?',(uid,));c.execute('DELETE FROM mfa WHERE user_id=?',(uid,))
                c.execute('DELETE FROM sessions WHERE user_id=?',(uid,));c.execute('DELETE FROM companion_connector_tokens WHERE user_id=?',(uid,));a.audit(c,u,'security_'+action,uid);r=a.redirect('/login');r.delete_cookie('session');return r
            else:a.fail(404,'Unknown action.')
            a.audit(c,u,'mfa_setup_started',uid);return a.redirect('/security')
