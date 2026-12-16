"""Local business workflows. No network calls, no real recipients."""
from request_security import bounded_body, token_equal
import hashlib, hmac, json, secrets, time
import growth_queue, pipeline
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs
from fastapi import Request
from fastapi.responses import JSONResponse, PlainTextResponse

SOURCES=['Website','Referral','LinkedIn','Workshop','Other']

def migrate(a,c):
    c.executescript((a.ROOT/'extensions.sql').read_text())
    c.executescript(growth_queue.SCHEMA)
    # Backfill only current stage: do not invent historical transitions.
    c.execute('INSERT INTO lead_events(lead_id,stage,created) SELECT id,stage,created FROM leads WHERE NOT EXISTS(SELECT 1 FROM lead_events e WHERE e.lead_id=leads.id)')

def consent(a,c,email):
    return not a.one(c,'SELECT 1 FROM suppression WHERE email=?',email) and bool(a.one(c,'SELECT 1 FROM leads WHERE email=? AND marketing=1',email) or a.one(c,'SELECT 1 FROM users WHERE email=? AND marketing=1',email))

def process(a,c,now=None):
    import engagement
    now=now or datetime.now(timezone.utc); counts={'reminders':0,'followups':0,'delivered':0,'suppressed':0}
    for r in a.allrows(c,"SELECT a.id,s.starts,COALESCE(u.email,l.email) email FROM appointments a JOIN slots s ON s.id=a.slot_id LEFT JOIN users u ON u.id=a.user_id LEFT JOIN leads l ON l.id=a.lead_id WHERE a.status='booked' AND s.starts>? AND s.starts<=?",now.isoformat(),(now+timedelta(hours=24)).isoformat()):
        key=f'reminder:{r["id"]}'
        if c.execute('INSERT OR IGNORE INTO reminder_runs(event_key) VALUES(?)',(key,)).rowcount:
            a.job(c,r['email'],'appointment_reminder','Synthetic appointment reminder for '+r['starts'],key);counts['reminders']+=1
    for r in a.allrows(c,"SELECT id FROM leads WHERE stage IN ('new','contacted','discovery_completed','offer_sent') AND datetime(created)<=datetime(?)",(now-timedelta(days=2)).isoformat()):
        key=f'lead_followup:{r["id"]}'
        if c.execute('INSERT OR IGNORE INTO reminder_runs(event_key) VALUES(?)',(key,)).rowcount:
            c.execute('INSERT INTO tasks(lead_id,title) VALUES(?,?)',(r['id'],'Review synthetic lead and decide next follow-up'));counts['followups']+=1
    counts['companion_reminders']=engagement.queue(a,c,now)
    for r in a.allrows(c,"SELECT * FROM outbox WHERE status='queued' ORDER BY id LIMIT 500"):
        allowed=(not r['marketing'] or consent(a,c,r['recipient'])) and engagement.reminder_allowed(a,c,r,now);status='simulated' if allowed else 'suppressed'
        c.execute('UPDATE outbox SET status=? WHERE id=?',(status,r['id']));counts['delivered' if allowed else 'suppressed']+=1
    import operations,acquisition
    acquisition.capture(a,c)
    operations.record(c,'local_reminders',counts)
    return counts

def funnel(a,c):
    return a.allrows(c,"SELECT l.source,COUNT(*) leads,SUM(CASE WHEN EXISTS(SELECT 1 FROM lead_events e WHERE e.lead_id=l.id AND e.stage='discovery_booked') THEN 1 ELSE 0 END) discoveries,SUM(CASE WHEN EXISTS(SELECT 1 FROM lead_events e WHERE e.lead_id=l.id AND e.stage='converted') THEN 1 ELSE 0 END) converted,COALESCE(SUM((SELECT COALESCE(SUM(p.amount),0) FROM purchases p JOIN users u ON p.user_id=u.id WHERE u.email=l.email AND p.status='paid')),0) revenue FROM leads l GROUP BY l.source ORDER BY leads DESC")

def issue(a,c,user_id):
    c.execute('UPDATE access_tokens SET used=1 WHERE user_id=?',(user_id,))
    token=secrets.token_urlsafe(32);c.execute('INSERT INTO access_tokens(digest,user_id,expires) VALUES(?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),user_id,int(time.time())+1800));return token

def personal_export(a,c,uid):
    # Explicit allowlist: no credentials, session tokens, other clients or internal audit.
    u=a.one(c,'SELECT id,email,name,role,region,marketing,created FROM users WHERE id=?',uid)
    data={'profile':dict(u)}
    for name,query in {
        'purchases':'SELECT id,program_id,amount,credits,status,created FROM purchases WHERE user_id=?',
        'subscriptions':'SELECT id,program_id,amount,credits,status,cycle,created FROM subscriptions WHERE user_id=?',
        'appointments':'SELECT a.id,a.status,s.starts,s.ends FROM appointments a JOIN slots s ON s.id=a.slot_id WHERE a.user_id=?',
        'agreements':'SELECT a.version,a.created,g.body,g.hash FROM acceptances a JOIN agreements g ON g.version=a.version WHERE a.user_id=?',
        'tasks':'SELECT id,title,done,created FROM tasks WHERE user_id=?',
        'requests':'SELECT id,kind,status,created FROM privacy WHERE user_id=?',
        'companion_membership':'SELECT price,period_end,renew,cycle FROM companion_memberships WHERE user_id=?',
        'companion_charges':'SELECT cycle,amount,created FROM companion_charges WHERE user_id=?',
        'companion_consents':'SELECT version,accepted FROM companion_consents WHERE user_id=?',
        'companion_responses':'SELECT topic,reply,created FROM companion_turns WHERE user_id=?',
        'companion_usage':'SELECT day,count FROM companion_usage WHERE user_id=?',
        'companion_memory':'SELECT enabled,CASE WHEN updated>=unixepoch()-2592000 THEN goal_id END AS goal_id,CASE WHEN updated>=unixepoch()-2592000 THEN intent END AS intent,CASE WHEN updated>=unixepoch()-2592000 THEN updated END AS updated FROM companion_memory WHERE user_id=? AND enabled=1',
        'companion_bookmarks':'SELECT goal_id,focus,updated FROM companion_bookmarks WHERE user_id=? AND updated>=unixepoch()-7776000',
        'companion_provider_usage':'SELECT day,count FROM companion_provider_usage WHERE user_id=?',
        'companion_goal_reviews':'SELECT goal_id,reviewed,revision,decision,completed,remaining_minutes FROM companion_goal_reviews WHERE user_id=?',
        'companion_checkins':'SELECT day,available,worked,status,blocker FROM companion_checkins WHERE user_id=?',
        'companion_step_events':'SELECT goal_id,ordinal,done,day FROM companion_step_events WHERE user_id=?',
        'companion_reminders':'SELECT cadence,hour,weekday FROM companion_reminder_prefs WHERE user_id=?',
        'companion_enrollments':'SELECT course FROM companion_enrollments WHERE user_id=?',
        'companion_lessons':'SELECT course,lesson FROM companion_course_progress WHERE user_id=?',
        'stripe_test_membership_orders':'SELECT id,amount,created,status,period_end,verified,cancel_requested,revoked,renew FROM stripe_membership_orders WHERE user_id=?',
        'stripe_test_membership_invoices':'SELECT i.id,i.amount,i.period_start,i.period_end,i.valid FROM stripe_membership_invoices i JOIN stripe_membership_orders o ON o.id=i.order_id WHERE o.user_id=?',
        'stripe_test_intake_orders':'SELECT id,slot_id,amount,created,status,appointment_id,cancel_requested FROM stripe_intake_orders WHERE user_id=?',
        'companion_intake_payments':'SELECT appointment_id,amount,created,refunded FROM companion_intake_payments WHERE user_id=?',
        'companion_preferences':'SELECT tone,detail,format,accountability FROM companion_preferences WHERE user_id=?',
        'companion_intake':'SELECT appointment_id,version,domain,days,minutes,blocker,style,cadence,tone,detail,format,accountability,approved,confirmed,revision,goal_id FROM companion_intakes WHERE user_id=?',
    }.items():data[name]=[dict(r) for r in a.allrows(c,query,uid)]
    import planner
    data['companion_goals']=planner.goals(c,uid)
    data['referral_preferences']={'link_active':bool(a.one(c,'SELECT 1 FROM referral_codes WHERE user_id=? AND active=1',uid)),'signup_attributed':bool(a.one(c,'SELECT 1 FROM referrals WHERE new_user_id=?',uid))}
    data['account_security']={'mfa_enabled':bool(a.one(c,'SELECT 1 FROM mfa WHERE user_id=? AND active=1',uid))}
    data['lead']=[dict(r) for r in a.allrows(c,'SELECT name,email,region,interest,source,stage,marketing,created FROM leads WHERE email=?',u['email'])]
    return data

def register(a):
    app=a.app
    @app.get('/growth')
    def growth(req:Request):
        with a.db() as c:
            a.auth(c,req,'owner')
            return a.page(req,c,'growth.html',review_queue=growth_queue.preview(c),pipeline=pipeline.report(c),sources=SOURCES,stages=a.STAGES,funnel=funnel(a,c),campaigns=a.allrows(c,"SELECT p.*, (SELECT COUNT(*) FROM campaign_targets t WHERE t.campaign_id=p.id) targets,(SELECT COUNT(*) FROM campaign_targets t JOIN outbox o ON o.event_key=t.event_key WHERE t.campaign_id=p.id AND o.status='simulated') delivered,(SELECT COUNT(*) FROM campaign_targets t JOIN outbox o ON o.event_key=t.event_key WHERE t.campaign_id=p.id AND o.status='suppressed') suppressed FROM campaigns p ORDER BY id DESC"),drafts=a.allrows(c,'SELECT * FROM content_drafts ORDER BY id DESC LIMIT 50'),timeline=a.allrows(c,'SELECT e.stage,e.created,l.name FROM lead_events e JOIN leads l ON l.id=e.lead_id ORDER BY e.id DESC LIMIT 50'))
    @app.get('/operations')
    def operations(req:Request):
        with a.db() as c:
            a.auth(c,req,'owner');return a.page(req,c,'operations.html',clients=a.allrows(c,"SELECT id,name,email FROM users WHERE role='client' ORDER BY id"),jobs=a.allrows(c,'SELECT kind,status,COUNT(*) n FROM outbox GROUP BY kind,status'))
    @app.get('/access')
    def access(req:Request):
        with a.db() as c:return a.page(req,c,'access.html')
    @app.get('/portal/export')
    def export(req:Request):
        with a.db() as c:
            u=a.auth(c,req,'client');return JSONResponse(personal_export(a,c,u['id']),headers={'Content-Disposition':'attachment; filename="my-synthetic-data.json"'})
    @app.post('/business/{action}')
    async def business(req:Request,action:str):
        if req.headers.get('origin') and req.headers['origin']!=str(req.base_url).rstrip('/'):a.fail(403,'Invalid origin.')
        if not req.headers.get('content-type','').startswith('application/x-www-form-urlencoded'):a.fail(415,'Invalid form.')
        raw=await bounded_body(req,16384)
        try:f={k:v[-1] for k,v in parse_qs(raw.decode(),keep_blank_values=True,max_num_fields=40).items()}
        except (ValueError,UnicodeError):a.fail(400,'Invalid form.')
        g=lambda k,d='':f.get(k,d)
        with a.db(True) as c:
            u=a.identity(c,req);csrf=u['csrf'] if u else req.cookies.get('anon_csrf','')
            if not csrf or not token_equal(csrf,g('csrf')):a.fail(403,'Invalid CSRF token.')
            if action=='redeem':
                if u:a.fail(409,'Sign out before redeeming an access code.')
                digest=hashlib.sha256(g('code').strip().encode()).hexdigest();r=a.one(c,'SELECT * FROM access_tokens WHERE digest=? AND used=0 AND expires>?',digest,int(time.time()))
                if not r or not 12<=len(g('password'))<=128:a.fail(400,'Invalid or expired code, or password length.')
                c.execute('UPDATE access_tokens SET used=1 WHERE digest=?',(digest,));c.execute('UPDATE users SET password=? WHERE id=?',(a.password(g('password')),r['user_id']));c.execute('DELETE FROM sessions WHERE user_id=?',(r['user_id'],));c.execute('DELETE FROM companion_connector_tokens WHERE user_id=?',(r['user_id'],));a.audit(c,None,'access_code_redeemed',r['user_id']);return a.redirect('/login','Password set. Sign in.')
            u=a.auth(c,req,'owner');target='/growth';id_=lambda:a.integer(g('id'))
            if action=='review_queue':
                if g('confirm')!='yes':a.fail(400,'Confirm the internal task selection.')
                try: growth_queue.confirm(c,g('revision'))
                except ValueError as exc:a.fail(409,str(exc))
            elif action=='campaign_create':
                source=g('source');stage=g('stage')
                if source not in ['All']+SOURCES or stage not in ['All']+a.STAGES:a.fail(400,'Invalid segment.')
                c.execute('INSERT INTO campaigns(title,body,source,stage) VALUES(?,?,?,?)',(a.text(g('title'),100),a.text(g('body'),4000),source,stage))
            elif action in ('campaign_approve','campaign_queue','campaign_cancel'):
                r=a.getrow(c,'campaigns',id_());expected={'campaign_approve':'draft','campaign_queue':'approved','campaign_cancel':None}[action]
                if expected and r['status']!=expected:a.fail(409,'Invalid campaign transition.')
                if action=='campaign_approve':c.execute("UPDATE campaigns SET status='approved' WHERE id=?",(r['id'],))
                elif action=='campaign_cancel':
                    if r['status']=='cancelled':a.fail(409,'Already cancelled.')
                    c.execute("UPDATE outbox SET status='suppressed' WHERE status='queued' AND event_key IN (SELECT event_key FROM campaign_targets WHERE campaign_id=?)",(r['id'],));c.execute("UPDATE campaigns SET status='cancelled' WHERE id=?",(r['id'],))
                else:
                    for l in a.allrows(c,"SELECT email FROM leads WHERE marketing=1 AND (?='All' OR source=?) AND (?='All' OR stage=?)",r['source'],r['source'],r['stage'],r['stage']):
                        if not consent(a,c,l['email']):continue
                        key=f'campaign:{r["id"]}:{l["email"]}';c.execute('INSERT INTO campaign_targets VALUES(?,?,?)',(r['id'],l['email'],key));a.job(c,l['email'],'campaign',r['title']+'\n\n'+r['body'],key,1)
                    c.execute("UPDATE campaigns SET status='queued' WHERE id=?",(r['id'],))
            elif action=='draft':
                topic=a.text(g('topic'),80);channel=g('channel')
                if channel not in ['LinkedIn','Newsletter','Workshop']:a.fail(400,'Invalid channel.')
                # Deterministic templates, not an LLM. Owner must review all copy.
                body={'LinkedIn':f'Working on {topic}? Start with one measurable objective, three next actions and a weekly review. What is your next concrete step?', 'Newsletter':f'This week: {topic}.\n1. Define a measurable objective.\n2. Identify your next three actions.\n3. Schedule a weekly progress review.\nEducational content only. Review before publication.', 'Workshop':f'{topic}: a practical project-planning workshop.\n10 min: objectives.\n20 min: action planning.\n15 min: review and next steps.\n5 min: questions.'}[channel]
                c.execute('INSERT INTO content_drafts(channel,title,body) VALUES(?,?,?)',(channel,topic,body))
            elif action=='tick':process(a,c);target='/operations'
            elif action in ('invite','reset'):
                if action=='invite':
                    e=a.email(g('email'));name=a.text(g('name'),80)
                    if a.one(c,'SELECT 1 FROM users WHERE email=?',e):a.fail(409,'Account exists.')
                    uid=c.execute("INSERT INTO users(email,name,password,role) VALUES(?,?,?,'client')",(e,name,a.password(secrets.token_urlsafe(48)))).lastrowid
                else:
                    client=a.getrow(c,'users',id_());uid=client['id']
                    if client['role']!='client':a.fail(403,'Client required.')
                code=issue(a,c,uid);a.audit(c,u,action,uid)
                return a.page(req,c,'access_code.html',code=code)
            else:a.fail(404,'Unknown business action.')
            a.audit(c,u,action,'business workflow');return a.redirect(target)
