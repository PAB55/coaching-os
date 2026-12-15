"""Opt-in opaque referral links; aggregate funnel and retention snapshots."""
from request_security import bounded_body, token_equal
import secrets,hmac,time,re
from urllib.parse import parse_qs
from fastapi import Request
SCHEMA='''CREATE TABLE IF NOT EXISTS referral_codes(user_id INTEGER PRIMARY KEY REFERENCES users(id),code TEXT UNIQUE NOT NULL,active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS referrals(new_user_id INTEGER PRIMARY KEY REFERENCES users(id),referrer_id INTEGER NOT NULL REFERENCES users(id),created INTEGER NOT NULL,CHECK(new_user_id!=referrer_id));
CREATE TABLE IF NOT EXISTS subscriber_snapshots(day TEXT PRIMARY KEY,observed INTEGER NOT NULL,accounts INTEGER NOT NULL,onboarded INTEGER NOT NULL,entitled INTEGER NOT NULL,CHECK(entitled<=onboarded AND onboarded<=accounts));'''
def find(c,code):
    if not re.fullmatch(r'[0-9a-f]{32}',code or ''):return None
    return c.execute('SELECT user_id FROM referral_codes WHERE code=? AND active=1',(code,)).fetchone()
def attribute(c,uid,code):
    r=find(c,code)
    if r and r[0]!=uid:c.execute('INSERT OR IGNORE INTO referrals VALUES(?,?,?)',(uid,r[0],int(time.time())))
def report(a,c):
    import companion,onboarding
    groups={'Referral':{'accounts':0,'onboarded':0,'active':0},'Other / unknown':{'accounts':0,'onboarded':0,'active':0}}
    cohorts={}
    for u in a.allrows(c,"SELECT id,substr(created,1,7) cohort,EXISTS(SELECT 1 FROM referrals r WHERE r.new_user_id=users.id) referred FROM users WHERE role='client'"):
        bucket=groups['Referral' if u['referred'] else 'Other / unknown'];cohort=cohorts.setdefault(u['cohort'],{'accounts':0,'onboarded':0,'active':0})
        ready=bool(onboarding.ready(c,u['id']));active=bool(ready and companion.consent(a,c,u['id']) and companion.active(companion.membership(a,c,u['id']),int(time.time())))
        for b in (bucket,cohort):b['accounts']+=1;b['onboarded']+=int(ready);b['active']+=int(active)
    return groups,sorted(cohorts.items(),reverse=True)
def capture(a,c,now=None):
    """One observed aggregate snapshot per actual UTC day; no historical backfill."""
    from datetime import datetime,timezone
    stamp=int(time.time() if now is None else now)
    day=datetime.fromtimestamp(stamp,timezone.utc).date().isoformat()
    if c.execute('SELECT 1 FROM subscriber_snapshots WHERE day=?',(day,)).fetchone():return False
    groups,_=report(a,c)
    counts=[sum(g[k] for g in groups.values()) for k in ('accounts','onboarded','active')]
    return bool(c.execute('INSERT OR IGNORE INTO subscriber_snapshots VALUES(?,?,?,?,?)',(day,stamp,*counts)).rowcount)

def register(a):
    @a.app.get('/referrals')
    def view(req:Request):
        with a.db() as c:
            u=a.auth(c,req);r=a.one(c,'SELECT * FROM referral_codes WHERE user_id=?',u['id']);groups,cohorts=report(a,c) if u['role']=='owner' else ({},[])
            return a.page(req,c,'referrals.html',code=r['code'] if r and r['active'] else None,groups=groups,cohorts=cohorts,history=a.allrows(c,'SELECT * FROM subscriber_snapshots ORDER BY day DESC LIMIT 90') if u['role']=='owner' else [])
    @a.app.post('/referrals/{action}')
    async def act(req:Request,action:str):
        if req.headers.get('origin') and req.headers['origin']!=str(req.base_url).rstrip('/'):a.fail(403,'Invalid origin.')
        if not req.headers.get('content-type','').startswith('application/x-www-form-urlencoded'):a.fail(415,'Invalid form.')
        raw=await bounded_body(req,2048)
        try:f={k:v[-1] for k,v in parse_qs(raw.decode(),max_num_fields=4).items()}
        except (ValueError,UnicodeError):a.fail(400,'Invalid form.')
        with a.db(True) as c:
            u=a.auth(c,req);uid=u['id']
            if not token_equal(u['csrf'],f.get('csrf','')):a.fail(403,'Invalid CSRF.')
            if action=='snapshot':
                if u['role']!='owner':a.fail(403,'Owner required.')
                captured=capture(a,c)
                return a.redirect('/referrals','Snapshot recorded.' if captured else 'Today already has a snapshot.')
            if u['role']!='client':a.fail(403,'Client required.')
            if action=='create' and f.get('agree')=='yes':c.execute('INSERT INTO referral_codes VALUES(?,?,1) ON CONFLICT(user_id) DO UPDATE SET code=excluded.code,active=1',(uid,secrets.token_hex(16)))
            elif action=='revoke':c.execute('UPDATE referral_codes SET active=0 WHERE user_id=?',(uid,))
            else:a.fail(400,'Invalid action or missing consent.')
            return a.redirect('/referrals')
