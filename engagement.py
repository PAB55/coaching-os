"""Consent-gated practical check-ins, learning programs and simulated reminders."""
from request_security import bounded_body, token_equal
from datetime import datetime,timedelta,timezone
import time,hmac
from urllib.parse import parse_qs
from fastapi import Request
import companion as cp
import onboarding,planner,courses as course_builder
import guidance, roadmap, progress_insights, adaptive_coaching, coaching_outcomes, coaching_feedback
import personalization
import engagement_store as mutations
from booking_store import BookingStore

# Immutable v1 curriculum: edits require a new version/key, not changing lesson indices.
COURSES={
 'weekly-v1':('Build a workable week', [('Choose priorities','List your commitments and select three deliverables you control.','Write three deliverables with completion criteria.'),('Budget time','Estimate work in minutes and reserve buffer time.','Schedule two focus blocks with a buffer.'),('Review and adjust','Compare planned tasks with completed tasks and carry forward unfinished work.','Choose one practical schedule change for next week.')]),
 'career-v1':('Career project toolkit',[('Define your target','Compare role descriptions against skills and preferences.','Write three role criteria.'),('Evidence of work','Describe projects using measurable results and accurate facts.','Draft three résumé bullets.'),('Application workflow','Organize applications, deadlines and follow-ups.','Make a five-entry application tracker.')]),
 'project-v1':('From idea to deliverable',[('Define done','Describe the output and what counts as finished.','Write a completion checklist.'),('Sequence tasks','Identify dependencies and choose the first feasible step.','Create a three-task sequence.'),('Review the result','Compare your output with your checklist and revise.','Record one revision and one next action.')])}
STATUS={'planned':'Planning only','worked':'Worked on my goal','finished':'Finished a task'}

def migrate(a,c):
    c.executescript((a.ROOT/'engagement.sql').read_text())
    coaching_feedback.migrate(c)
    c.executescript(course_builder.SCHEMA)
    c.executescript(roadmap.SCHEMA)
    cols={r[1] for r in c.execute('PRAGMA table_info(companion_reminder_prefs)')}
    if 'hour' not in cols:c.execute('ALTER TABLE companion_reminder_prefs ADD COLUMN hour INTEGER NOT NULL DEFAULT 9 CHECK(hour BETWEEN 8 AND 20)')
    if 'weekday' not in cols:c.execute('ALTER TABLE companion_reminder_prefs ADD COLUMN weekday INTEGER NOT NULL DEFAULT 0 CHECK(weekday BETWEEN 0 AND 6)')

def due(pref,local):
    return pref['hour']<=local.hour<=20 and (pref['cadence']=='daily' or (pref['cadence']=='weekly' and local.weekday()==pref['weekday']))
def eligible(a,c,uid,now=None):
    u=a.one(c,'SELECT region,role FROM users WHERE id=?',uid)
    return bool(u and u['role']=='client' and u['region']=='NY' and onboarding.ready(c,uid) and cp.consent(a,c,uid) and cp.active(cp.membership(a,c,uid),int(time.time()) if now is None else now))

def today(a):return datetime.now(a.TZ).date()
def recommend(c,uid,day,minutes=None,blocker=None):
    goals=planner.goals(c,uid);pending=[(g,s) for g in goals for s in g['steps'] if not s['done']]
    if not pending:return 'No pending milestones. Review your completed work or create a new practical goal.'
    # First incomplete step per goal; earliest due first, then shorter step, stable id.
    first=[(g,next(s for s in g['steps'] if not s['done'])) for g in goals if g['completed']<g['total']]
    g,s=min(first,key=lambda p:(p[1]['due'],p[1]['minutes'],p[0]['id']))
    available=min(g['minutes'],minutes) if minutes is not None else g['minutes']
    if available==0:return 'You have no time available today. Choose your next available work block; there is no requirement to catch up today.'
    return f"Priority: {g['title']} — {s['title']}. Reserve {min(available,s['minutes'])} minutes (estimated {s['minutes']} total; due {s['due']}). "+planner.BLOCKERS[blocker or g['blocker']]

def adjustment_context(c,uid,day,strategy,checkin,comparison,history):
    intake=onboarding.context(c,uid)
    prefs=personalization.effective(c,uid,intake)
    prior=coaching_feedback.prior_for_goal(c,uid,day,comparison)
    adjustment=adaptive_coaching.recommend(comparison,checkin,history,prefs,prior)
    binding=[intake['appointment_id'],intake['revision']] if intake else None
    feedback=coaching_feedback.context(uid,day,comparison,checkin,strategy,adjustment,binding,adaptive_coaching.alternative_offered(checkin['blocker'],prior) if checkin else False)
    return adjustment,feedback


def report(c,uid,day,window=7):
    start=(day-timedelta(days=window-1)).isoformat();end=day.isoformat()
    rows=c.execute('SELECT * FROM companion_checkins WHERE user_id=? AND day BETWEEN ? AND ? ORDER BY day DESC',(uid,start,end)).fetchall()
    # Count distinct currently complete steps whose latest change is within this window; no inflated toggles.
    completions=c.execute('SELECT COUNT(*) FROM companion_step_events e JOIN companion_steps s ON s.goal_id=e.goal_id AND s.ordinal=e.ordinal WHERE e.user_id=? AND e.day BETWEEN ? AND ? AND e.done=1 AND s.done=1 AND e.id=(SELECT MAX(x.id) FROM companion_step_events x WHERE x.goal_id=e.goal_id AND x.ordinal=e.ordinal)',(uid,start,end)).fetchone()[0]
    return {'start':start,'end':end,'days':len(rows),'minutes':sum(r['worked'] for r in rows),'completed':completions,'history':rows,'next':recommend(c,uid,day,rows[0]['available'] if rows and rows[0]['day']==end else None,rows[0]['blocker'] if rows and rows[0]['day']==end else None)}

def step_event(c,uid,gid,ordinal,done,day):
    c.execute('INSERT INTO companion_step_events(user_id,goal_id,ordinal,done,day) VALUES(?,?,?,?,?)',(uid,gid,ordinal,done,day.isoformat()))

def clear(c,uid):
    import intelligence
    intelligence.forget(c,uid)
    import personalization
    personalization.clear(c,uid)
    c.execute('DELETE FROM companion_turns WHERE user_id=?',(uid,))
    for t in ('companion_goal_reviews','companion_checkins','companion_step_events','companion_course_progress','companion_enrollments','companion_reminder_prefs'):
        c.execute(f'DELETE FROM {t} WHERE user_id=?',(uid,))
    c.execute("UPDATE outbox SET status='suppressed' WHERE kind='companion_reminder' AND status='queued' AND recipient=(SELECT email FROM users WHERE id=?)",(uid,))

def reminder_allowed(a,c,row,now):
    if row['kind']!='companion_reminder':return True
    u=a.one(c,'SELECT id FROM users WHERE email=?',row['recipient'])
    if not u or not eligible(a,c,u['id'],int(now.timestamp())) or a.one(c,'SELECT 1 FROM suppression WHERE email=?',row['recipient']):return False
    pref=a.one(c,'SELECT * FROM companion_reminder_prefs WHERE user_id=?',u['id'])
    # Recheck cadence and current local date immediately before simulated delivery.
    local=now.astimezone(a.TZ).date();key=f'companion:{u["id"]}:{pref["cadence"]}:{local.isoformat()}' if pref else ''
    if not pref or key!=row['event_key'] or not due(pref,now.astimezone(a.TZ)):return False
    return not bool(a.one(c,'SELECT 1 FROM companion_checkins WHERE user_id=? AND day=?',u['id'],local.isoformat()))

def queue(a,c,now):
    local=now.astimezone(a.TZ);n=0
    for r in a.allrows(c,'SELECT p.*,u.email FROM companion_reminder_prefs p JOIN users u ON u.id=p.user_id'):
        if not due(r,local):continue
        key=f'companion:{r["user_id"]}:{r["cadence"]}:{local.date().isoformat()}'
        row={'kind':'companion_reminder','recipient':r['email'],'event_key':key}
        if reminder_allowed(a,c,row,now) and not a.one(c,"SELECT 1 FROM outbox WHERE event_key=? OR (event_key IN (?,?) AND status IN ('queued','simulated'))",key,f'companion:{r["user_id"]}:daily:{local.date().isoformat()}',f'companion:{r["user_id"]}:weekly:{local.date().isoformat()}'):
            a.job(c,r['email'],'companion_reminder','Synthetic reminder: visit your private planning workspace to review your next steps.',key);n+=1
    return n

def register(a):
    course_builder.register(a)
    @a.app.get('/development')
    def view(req:Request, strategy:str="deadline"):
        with a.db() as c:
            u=a.auth(c,req,'client');uid=u['id'];allowed=eligible(a,c,uid)
            if not allowed:return a.page(req,c,'development.html',allowed=False)
            pref=a.one(c,'SELECT * FROM companion_reminder_prefs WHERE user_id=?',uid)
            if strategy not in guidance.STRATEGIES:a.fail(400,'Unknown comparison strategy.')
            day=today(a);checkin=a.one(c,'SELECT available,blocker FROM companion_checkins WHERE user_id=? AND day=?',uid,day.isoformat())
            available=checkin['available'] if checkin else None
            comparison=guidance.choices(c,uid,day,available,strategy)
            allocation=guidance.daily_plan(comparison,available)
            history=progress_insights.review(c,uid,day)
            adjustment,feedback=adjustment_context(c,uid,day,strategy,checkin,comparison,history)
            return a.page(req,c,'development.html',allowed=True,report=report(c,uid,day),monthly=report(c,uid,day,30),roadmaps=roadmap.overview(c,uid,day),windows=planner.WINDOWS,budgets=planner.BUDGETS,comparison=comparison,allocation=allocation,progress_review=progress_insights.reply(history),adaptive_adjustment=adjustment,feedback=feedback,feedback_summary=coaching_feedback.reply(coaching_feedback.summary(c,uid,day)),tactic_summary=coaching_feedback.tactic_reply(coaching_feedback.tactic_summary(c,uid,day)),outcome_review=coaching_outcomes.reply(coaching_outcomes.review(c,uid,day)),strategy=strategy,strategies=guidance.STRATEGIES,available=available,recommendations=guidance.learning(c,uid),status=STATUS,blockers=planner.BLOCKERS,pref=pref['cadence'] if pref else 'off',reminder_hour=pref['hour'] if pref else 9,reminder_weekday=pref['weekday'] if pref else 0,courses=[(k,v, bool(a.one(c,'SELECT 1 FROM companion_enrollments WHERE user_id=? AND course=?',uid,k)),{r[0] for r in a.allrows(c,'SELECT lesson FROM companion_course_progress WHERE user_id=? AND course=?',uid,k)}) for k,v in course_builder.catalog(c).items() if a.one(c,'SELECT 1 FROM companion_course_catalog WHERE course=? AND enabled=1',k)])
    @a.app.get('/development/admin')
    def admin(req:Request):
        with a.db() as c:
            a.auth(c,req,'owner');return a.page(req,c,'development_admin.html',courses=[(k,v,bool(a.one(c,'SELECT 1 FROM companion_course_catalog WHERE course=? AND enabled=1',k)),a.scalar(c,'SELECT COUNT(*) FROM companion_enrollments WHERE course=?',k)) for k,v in course_builder.catalog(c).items()],checkins=a.scalar(c,'SELECT COUNT(*) FROM companion_checkins'),optins=a.scalar(c,"SELECT COUNT(*) FROM companion_reminder_prefs WHERE cadence!='off'"))
    @a.app.post('/development/{action}')
    async def action(req:Request,action:str):
        if req.headers.get('origin') and req.headers['origin']!=str(req.base_url).rstrip('/'):a.fail(403,'Invalid origin.')
        if not req.headers.get('content-type','').startswith('application/x-www-form-urlencoded'):a.fail(415,'Invalid form.')
        raw=await bounded_body(req,8192)
        try:f={k:v[-1] for k,v in parse_qs(raw.decode(),keep_blank_values=True,max_num_fields=12).items()}
        except (ValueError,UnicodeError):a.fail(400,'Invalid form.')
        g=lambda k:f.get(k,'')
        with a.db(True) as c:
            u=a.auth(c,req,'owner' if action=='publish' else 'client');uid=u['id']
            if not token_equal(u['csrf'],g('csrf')):a.fail(403,'Invalid CSRF.')
            course=g('course');store=BookingStore(c,'sqlite')
            if action=='publish':
                if course not in course_builder.catalog(c) or g('enabled') not in ('0','1') or (g('enabled')=='1' and g('reviewed')!='yes'):a.fail(400,'Review the synthetic lesson content before enabling it.')
                c.execute('INSERT INTO companion_course_catalog VALUES(?,?) ON CONFLICT(course) DO UPDATE SET enabled=excluded.enabled',(course,int(g('enabled'))));a.audit(c,u,'demo_course_visibility',course);return a.redirect('/development/admin')
            if action=='reminders' and g('cadence')=='off':
                mutations.reminders(store,uid,'off');return a.redirect('/development')
            if action=='feedback_delete':
                if g('confirm')!='yes':a.fail(400,'Confirm deletion of your coaching feedback.')
                c.execute('DELETE FROM companion_coaching_feedback WHERE user_id=?',(uid,))
                return a.redirect('/development')
            if not eligible(a,c,uid):a.fail(403,'Confirmed intake, consent and active membership required.')
            if action=='checkin':
                available=a.integer(g('available'),0,120);worked=a.integer(g('worked'),0,240)
                if g('status') not in STATUS or g('blocker') not in planner.BLOCKERS:a.fail(400,'Invalid check-in.')
                mutations.checkin(store,uid,today(a),available,worked,g('status'),g('blocker'))
            elif action=='coaching_feedback':
                strategy=g('strategy')
                if strategy not in guidance.STRATEGIES:a.fail(400,'Unknown comparison strategy.')
                day=today(a)
                checkin=a.one(c,'SELECT available,blocker FROM companion_checkins WHERE user_id=? AND day=?',uid,day.isoformat())
                comparison=guidance.choices(c,uid,day,checkin['available'] if checkin else None,strategy)
                _,feedback=adjustment_context(c,uid,day,strategy,checkin,comparison,progress_insights.review(c,uid,day))
                try:coaching_feedback.save(c,uid,day,feedback,g('token'),g('rating'),g('tactic') or 'unspecified')
                except ValueError as e:a.fail(400,str(e))
                except RuntimeError as e:a.fail(409,str(e))
                return a.redirect('/development?strategy='+strategy)
            elif action=='review':
                gid=a.integer(g('goal'));decision=g('decision')
                if g('confirm')!='yes':a.fail(400,'Confirm your review choice.')
                try:
                    roadmap.apply(c,uid,gid,today(a),g('version'),decision,a.integer(g('days'),7,30) if decision=='replan' else None,a.integer(g('minutes'),15,60) if decision=='replan' else None,g('blocker'))
                except LookupError as e:a.fail(404,str(e))
                except RuntimeError as e:a.fail(409,str(e))
                except ValueError as e:a.fail(400,str(e))
            elif action=='reminders':
                if g('cadence') not in ('daily','weekly') or g('agree')!='yes':a.fail(400,'Explicit opt-in required.')
                hour=a.integer(g('hour') or '9',8,20);weekday=a.integer(g('weekday') or '0',0,6)
                mutations.reminders(store,uid,g('cadence'),hour,weekday)
            elif action in ('enroll','lesson'):
                catalog=course_builder.catalog(c)
                if course not in catalog or not store.one('engagement_course_enabled',course):a.fail(404,'Course unavailable.')
                if action=='enroll':mutations.enroll(store,uid,course)
                else:
                    if not store.one('engagement_enrolled',uid,course):a.fail(403,'Enroll first.')
                    count=len(catalog[course][1])
                    ordinal=a.integer(g('lesson'),0,count-1)
                    if g('done') not in ('0','1'):a.fail(400,'Invalid completion.')
                    mutations.lesson(store,uid,course,ordinal,int(g('done')),count)
            else:a.fail(404,'Unknown action.')
            return a.redirect('/development')
