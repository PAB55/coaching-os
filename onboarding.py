"""Session-gated, structured nonclinical onboarding. Synthetic only."""
from request_security import bounded_body, token_equal
from datetime import datetime,timezone
import planner,hmac,time,os
import personalization
import stripe_intake
from urllib.parse import parse_qs
from fastapi import Request

VERSION='planning-intake-v1'
STYLES={'direct':'Direct checklist','structured':'Step-by-step guidance','reflective':'Review practical options'}
CADENCES={'daily':'Daily check-in preference','weekly':'Weekly review preference','manual':'On demand'}

def demo_fee():
    """Explicitly configured sandbox fee, cents; never charges real money."""
    raw=os.getenv('ONBOARDING_DEMO_FEE_CENTS','0')
    if not raw.isascii() or not raw.isdigit() or len(raw)>6 or int(raw)>100000:
        raise ValueError('Invalid ONBOARDING_DEMO_FEE_CENTS; use 0–100000.')
    return int(raw)

def refund(c,appointment_id,now=None):
    c.execute("UPDATE stripe_intake_orders SET status='refund_due' WHERE appointment_id=? AND status='booked' AND EXISTS(SELECT 1 FROM appointments WHERE id=? AND status='cancelled')",(appointment_id,appointment_id))
    # Idempotent: one full synthetic refund, exclusively for a cancelled booking.
    c.execute("UPDATE companion_intake_payments SET refunded=? WHERE appointment_id=? AND refunded IS NULL AND EXISTS(SELECT 1 FROM appointments WHERE id=? AND status='cancelled')",(int(time.time()) if now is None else now,appointment_id,appointment_id))

def profile(c,uid):
    return c.execute('SELECT p.*,a.status AS appointment_status,s.starts,s.ends FROM companion_intakes p JOIN appointments a ON a.id=p.appointment_id JOIN slots s ON s.id=a.slot_id WHERE p.user_id=?',(uid,)).fetchone()

def ready(c,uid):
    p=profile(c,uid)
    return bool(p and p['appointment_status']=='completed' and p['version']==VERSION and p['confirmed'] and p['approved'] and p['ends']<=datetime.now(timezone.utc).isoformat())

def available(a,c):
    return [s for s in a.allrows(c,"SELECT s.* FROM slots s WHERE s.closed=0 AND kind='discovery' AND starts>? AND NOT EXISTS(SELECT 1 FROM appointments a JOIN slots b ON b.id=a.slot_id WHERE a.status!='cancelled' AND b.starts<s.ends AND b.ends>s.starts) ORDER BY starts",datetime.now(timezone.utc).isoformat()) if not stripe_intake.hold_conflict(c,s)]

def context(c,uid):
    p=profile(c,uid)
    if not ready(c,uid):return None
    return dict(p)

def register(a):
    def fields(req,f,u):
        if not token_equal(u['csrf'],f.get('csrf','')):a.fail(403,'Invalid CSRF.')
    @a.app.get('/onboarding')
    def client(req:Request):
        with a.db() as c:
            u=a.auth(c,req,'client');return a.page(req,c,'onboarding.html',profile=profile(c,u['id']),slots=available(a,c),ready=ready(c,u['id']),catalog=planner.CATALOG,styles=STYLES,cadences=CADENCES,version=VERSION,preference_fields=personalization.FIELDS,fee=demo_fee(),stripe_mode=stripe_intake.enabled(),payment=a.one(c,'SELECT * FROM companion_intake_payments WHERE appointment_id=(SELECT appointment_id FROM companion_intakes WHERE user_id=?)',u['id']))
    @a.app.get('/onboarding/admin')
    def owner(req:Request):
        with a.db() as c:
            a.auth(c,req,'owner');rows=a.allrows(c,'SELECT p.*,u.name,u.email,a.status AS appointment_status,s.starts,s.ends FROM companion_intakes p JOIN users u ON u.id=p.user_id JOIN appointments a ON a.id=p.appointment_id JOIN slots s ON s.id=a.slot_id ORDER BY s.starts');return a.page(req,c,'onboarding_admin.html',rows=rows,catalog=planner.CATALOG,styles=STYLES,cadences=CADENCES,windows=planner.WINDOWS,budgets=planner.BUDGETS,blockers=planner.BLOCKERS,version=VERSION,preference_fields=personalization.FIELDS,now=datetime.now(timezone.utc).isoformat())
    @a.app.post('/onboarding/{action}')
    async def action(req:Request,action:str):
        if req.headers.get('origin') and req.headers['origin']!=str(req.base_url).rstrip('/'):a.fail(403,'Invalid origin.')
        if not req.headers.get('content-type','').startswith('application/x-www-form-urlencoded'):a.fail(415,'Invalid form.')
        raw=await bounded_body(req,8192)
        try:f={k:v[-1] for k,v in parse_qs(raw.decode(),keep_blank_values=True,max_num_fields=24).items()}
        except (ValueError,UnicodeError):a.fail(400,'Invalid form.')
        g=lambda k:f.get(k,'');owner_action=action in ('draft','approve','complete','revoke')
        if action not in ('book','confirm','reset','draft','approve','complete','revoke'):a.fail(404,'Unknown action.')
        with a.db(True) as c:
            u=a.auth(c,req,'owner' if owner_action else 'client');fields(req,f,u);uid=a.integer(g('user')) if owner_action else u['id'];p=profile(c,uid);now=datetime.now(timezone.utc).isoformat()
            if not owner_action and u['region']!='NY':a.fail(403,'NY synthetic demo only.')
            if action=='book':
                if stripe_intake.enabled() or a.one(c,"SELECT 1 FROM stripe_intake_orders WHERE user_id=? AND status IN ('pending','refund_due')",uid):a.fail(409,'Use test checkout or resolve existing order.')
                if g('agree')!='yes':a.fail(400,'Consent to structured planning intake required.')
                fee=demo_fee()
                if fee and (g('pay')!='yes' or g('amount')!=str(fee)):a.fail(409,'Review and confirm the current simulated session fee.')
                if p and p['appointment_status']!='cancelled':a.fail(409,'An intake already exists. Contact the owner or cancel a pending booking.')
                sid=a.integer(g('slot'));s=next((s for s in available(a,c) if s['id']==sid),None)
                if not s:a.fail(409,'Slot unavailable.')
                aid=c.execute("INSERT INTO appointments(user_id,slot_id,status) VALUES(?,?,'booked')",(uid,sid)).lastrowid
                c.execute('DELETE FROM companion_intakes WHERE user_id=?',(uid,))
                c.execute('INSERT INTO companion_intakes(user_id,appointment_id,version) VALUES(?,?,?)',(uid,aid,VERSION))
                if fee:c.execute('INSERT INTO companion_intake_payments(appointment_id,user_id,amount,created) VALUES(?,?,?,?)',(aid,uid,fee,int(time.time())))
                a.job(c,u['email'],'appointment','A synthetic companion intake appointment was scheduled.',f'appointment:{aid}')
            elif not p:a.fail(404,'Intake not found.')
            elif action=='complete':
                if p['appointment_status']!='booked' or p['ends']>now or g('attended')!='yes':a.fail(409,'The booked session must have ended and attendance must be confirmed.')
                c.execute("UPDATE appointments SET status='completed' WHERE id=?",(p['appointment_id'],))
            elif action in ('draft','approve'):
                if p['appointment_status'] not in ('booked','completed'):a.fail(409,'A valid booked session is required.')
                if action=='approve' and (p['appointment_status']!='completed' or p['ends']>now or g('reviewed')!='yes'):a.fail(409,'Completed session and owner scope review required.')
                if p['confirmed']:a.fail(409,'Revoke the existing profile before editing.')
                domain=g('domain');days=a.integer(g('days'));minutes=a.integer(g('minutes'));blocker=g('blocker');style=g('style');cadence=g('cadence')
                if domain not in planner.CATALOG or days not in planner.WINDOWS or minutes not in planner.BUDGETS or blocker not in planner.BLOCKERS or style not in STYLES or cadence not in CADENCES:a.fail(400,'Invalid structured questionnaire choices.')
                if sum(m for _,m in planner.CATALOG[domain][1])>days*minutes:a.fail(400,'Plan exceeds the time budget.')
                prefs=personalization.intake_values(f,p)
                if not personalization.validate(prefs):a.fail(400,'Invalid structured personalization choices.')
                c.execute('UPDATE companion_intakes SET version=?,domain=?,days=?,minutes=?,blocker=?,style=?,cadence=?,approved=?,confirmed=NULL,revision=revision+1,tone=?,detail=?,format=?,accountability=? WHERE user_id=?',(VERSION,domain,days,minutes,blocker,style,cadence,int(time.time()) if action=='approve' else None,*(prefs[k] for k in personalization.FIELDS),uid))
            elif action=='confirm':
                if p['appointment_status']!='completed' or not p['approved'] or p['version']!=VERSION or g('agree')!='yes' or p['ends']>now:a.fail(403,'Review the approved questionnaire first.')
                if g('revision')!=str(p['revision']) or g('appointment')!=str(p['appointment_id']):a.fail(409,'The questionnaire changed. Review the latest version.')
                if not p['confirmed']:
                    try:gid=planner.make_plan(c,uid,p['domain'],p['days'],p['minutes'],datetime.now(a.TZ).date())
                    except ValueError as e:a.fail(409,str(e))
                    c.execute('UPDATE companion_goals SET blocker=? WHERE id=?',(p['blocker'],gid));c.execute('UPDATE companion_intakes SET confirmed=?,goal_id=? WHERE user_id=?',(int(time.time()),gid,uid))
            elif action in ('reset','revoke'):
                import client_connector
                client_connector.revoke(c,uid)
                import stripe_membership
                stripe_membership.revoke(c,uid)
                import engagement
                engagement.clear(c,uid)
                if p['appointment_status']=='booked':
                    c.execute("UPDATE appointments SET status='cancelled' WHERE id=?",(p['appointment_id'],));refund(c,p['appointment_id'])
                if p['goal_id']:c.execute('DELETE FROM companion_goals WHERE id=? AND user_id=?',(p['goal_id'],uid))
                c.execute('DELETE FROM companion_intakes WHERE user_id=?',(uid,));c.execute('UPDATE companion_memberships SET renew=0 WHERE user_id=?',(uid,))
            a.audit(c,u,'companion_intake_'+action,uid)
            return a.redirect('/onboarding/admin' if owner_action else '/onboarding')
