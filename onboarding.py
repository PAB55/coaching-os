"""Session-gated, structured nonclinical onboarding. Synthetic only."""
from request_security import bounded_body, token_equal
from datetime import datetime,timezone
import planner,hmac,time,os
import personalization
import stripe_intake
from urllib.parse import parse_qs
from fastapi import Request
from booking_store import BookingStore, fail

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
    from booking_store import BookingStore, mark_cancelled_refunds
    mark_cancelled_refunds(BookingStore(c,'sqlite'),appointment_id,now)

def profile(c,uid):
    return BookingStore(c,'sqlite').one('profile_full',uid)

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
                from booking_store import book_demo_intake
                book_demo_intake(BookingStore(c,'sqlite'),uid,a.integer(g('slot')),fee,VERSION)
            elif not p:a.fail(404,'Intake not found.')
            elif action=='complete':
                from booking_store import complete_intake
                complete_intake(BookingStore(c,'sqlite'),uid,u,g('attended')=='yes')
            elif action in ('draft','approve'):
                values={k:g(k) for k in ('domain','blocker','style','cadence')}
                values.update(days=a.integer(g('days')),minutes=a.integer(g('minutes')))
                save_profile(BookingStore(c,'sqlite'),uid,u,action,values,personalization.intake_values(f,p),g('reviewed')=='yes')
            elif action=='confirm':
                confirm_profile(BookingStore(c,'sqlite'),uid,u,g('revision'),g('appointment'),g('agree')=='yes',datetime.now(a.TZ).date())
            elif action in ('reset','revoke'):
                import client_connector
                client_connector.revoke(c,uid)
                import stripe_membership
                stripe_membership.revoke(c,uid)
                import engagement
                engagement.clear(c,uid)
                if p['appointment_status']=='booked':
                    from booking_store import transition
                    transition(BookingStore(c,'sqlite'),p['appointment_id'],u,'cancel')
                if p['goal_id']:c.execute('DELETE FROM companion_goals WHERE id=? AND user_id=?',(p['goal_id'],uid))
                c.execute('DELETE FROM companion_intakes WHERE user_id=?',(uid,));c.execute('UPDATE companion_memberships SET renew=0 WHERE user_id=?',(uid,))
            a.audit(c,u,'companion_intake_'+action,uid)
            return a.redirect('/onboarding/admin' if owner_action else '/onboarding')


def save_profile(store,uid,actor,action,values,prefs,reviewed,now=None):
    """Shared questionnaire transaction; caller owns authentication and writer lock."""
    if actor['role']!='owner':fail(403,'Owner required.')
    if action not in ('draft','approve'):fail(400,'Invalid questionnaire action.')
    p=store.one('profile_full',uid)
    if not p:fail(404,'Intake not found.')
    now=datetime.now(timezone.utc) if now is None else now
    if p['appointment_status'] not in ('booked','completed'):fail(409,'A valid booked session is required.')
    if action=='approve' and (p['appointment_status']!='completed' or p['ends']>now.isoformat() or reviewed is not True):fail(409,'Completed session and owner scope review required.')
    if p['confirmed']:fail(409,'Revoke the existing profile before editing.')
    domain,days,minutes,blocker,style,cadence=(values[k] for k in ('domain','days','minutes','blocker','style','cadence'))
    if domain not in planner.CATALOG or days not in planner.WINDOWS or minutes not in planner.BUDGETS or blocker not in planner.BLOCKERS or style not in STYLES or cadence not in CADENCES:fail(400,'Invalid structured questionnaire choices.')
    if sum(m for _,m in planner.CATALOG[domain][1])>days*minutes:fail(400,'Plan exceeds the time budget.')
    if not personalization.validate(prefs):fail(400,'Invalid structured personalization choices.')
    approved=int(now.timestamp()) if action=='approve' else None
    result=store.execute('save_profile',VERSION,domain,days,minutes,blocker,style,cadence,approved,*(prefs[k] for k in personalization.FIELDS),uid,p['appointment_id'],p['revision'])
    if result.rowcount!=1:fail(409,'Questionnaire changed.')


def confirm_profile(store,uid,actor,revision,appointment,agreed,today,now=None):
    """Accept exactly the approved revision; create goal and milestones atomically."""
    if actor['role']!='client' or actor['id']!=uid:fail(403,'Client required.')
    p=store.one('profile_full',uid)
    if not p:fail(404,'Intake not found.')
    now=datetime.now(timezone.utc) if now is None else now
    if p['appointment_status']!='completed' or not p['approved'] or p['version']!=VERSION or agreed is not True or p['ends']>now.isoformat():fail(403,'Review the approved questionnaire first.')
    if revision!=str(p['revision']) or appointment!=str(p['appointment_id']):fail(409,'The questionnaire changed. Review the latest version.')
    if p['confirmed']:return p['goal_id']
    try:gid=planner.make_plan_shared(store,uid,p['domain'],p['days'],p['minutes'],today)
    except ValueError as exc:fail(409,str(exc))
    store.execute('goal_blocker',p['blocker'],gid,uid)
    if store.execute('confirm_profile',int(now.timestamp()),gid,uid,p['appointment_id'],p['revision']).rowcount!=1:fail(409,'Questionnaire changed.')
    return gid
