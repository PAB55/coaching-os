from datetime import datetime,timedelta,timezone
from test_workflows import env,login,token
from test_companion import setup,post as cp
from test_onboarding import intake_post
import app as a
import engagement as e
import business

def post(c,action,**fields):
    path='/development/admin' if action=='publish' else '/development'
    return c.post('/development/'+action,data={'csrf':token(c,path),**fields},follow_redirects=False)

def test_checkins_adapt_chat_and_report(env):
    c=login('client@example.test',env);other=login('other@example.test',env);o=login('owner@example.test',env)
    assert post(c,'checkin',available=15,worked=0,status='planned',blocker='time').status_code==403
    setup(c,env);data=c.get('/portal/export').json();gid=data['companion_goals'][0]['id']
    assert post(c,'checkin',available=-1,worked=0,status='planned',blocker='time').status_code==400
    assert post(c,'checkin',available=0,worked=10,status='worked',blocker='time').status_code==303
    assert 'no available time today' in cp(c,'chat',message='What should I do today?',goal=gid).text
    assert post(c,'checkin',available=5,worked=15,status='worked',blocker='clarity').status_code==303
    assert 'Reserve 5 minutes today' in cp(c,'chat',message='What should I do today?',goal=gid).text
    assert 'Reserve 5 minutes' in cp(c,'chat',message='plan all my goals').text
    for val in ('1','1','0','1'):
        assert cp(c,'goal_step',goal=gid,ordinal=0,done=val).status_code==303
    data=c.get('/portal/export').json();assert len(data['companion_checkins'])==1 and len(data['companion_step_events'])==3
    uid=data['profile']['id']
    with a.db() as db:
        r=e.report(db,uid,e.today(a));assert (r['days'],r['minutes'],r['completed'])==(1,15,1)
    assert not other.get('/portal/export').json()['companion_checkins']
    assert '15 min worked' not in o.get('/development/admin').text
    assert cp(c,'withdraw').status_code==303
    data=c.get('/portal/export').json();assert not data['companion_checkins'] and not data['companion_step_events']

def test_courses_and_revocation(env):
    c=login('client@example.test',env);o=login('owner@example.test',env);other=login('other@example.test',env);setup(c,env)
    assert post(c,'enroll',course='career-v1').status_code==404
    assert post(o,'publish',course='career-v1',enabled=1).status_code==400
    assert post(o,'publish',course='career-v1',enabled=1,reviewed='yes').status_code==303
    assert post(c,'lesson',course='career-v1',lesson=0,done=1).status_code==403
    assert post(c,'enroll',course='career-v1').status_code==303
    assert 'Draft three résumé bullets' in c.get('/development').text
    assert post(c,'lesson',course='career-v1',lesson=3,done=1).status_code==400
    assert post(c,'lesson',course='career-v1',lesson=1,done=1).status_code==303
    assert post(c,'lesson',course='career-v1',lesson=1,done=1).status_code==303
    assert len(c.get('/portal/export').json()['companion_lessons'])==1
    assert not other.get('/portal/export').json()['companion_lessons']
    assert post(o,'publish',course='career-v1',enabled=0).status_code==303
    assert post(c,'lesson',course='career-v1',lesson=2,done=1).status_code==404
    uid=c.get('/portal/export').json()['profile']['id']
    assert intake_post(o,'revoke',user=uid).status_code==303
    data=c.get('/portal/export').json();assert not data['companion_lessons'] and not data['companion_enrollments']
    assert post(c,'enroll',course='career-v1').status_code==403

def test_reminders_consent_dedup_and_expiry(env):
    c=login('client@example.test',env);setup(c,env);uid=c.get('/portal/export').json()['profile']['id']
    assert post(c,'reminders',cadence='daily').status_code==400
    assert post(c,'reminders',cadence='daily',agree='yes').status_code==303
    now=datetime.now(a.TZ).replace(hour=10,minute=0,second=0,microsecond=0).astimezone(timezone.utc)
    with a.db(True) as db:
        assert e.queue(a,db,now)==1;assert e.queue(a,db,now)==0
        row=a.one(db,"SELECT * FROM outbox WHERE kind='companion_reminder'");assert e.reminder_allowed(a,db,row,now)
        db.execute('UPDATE companion_memberships SET period_end=0 WHERE user_id=?',(uid,))
        assert not e.reminder_allowed(a,db,row,now)
        business.process(a,db,now);assert a.one(db,'SELECT status FROM outbox WHERE id=?',row['id'])[0]=='suppressed'
    assert post(c,'reminders',cadence='off').status_code==303
    assert not c.get('/portal/export').json()['companion_reminders']

def test_reminders_skip_checkin_and_revocation(env):
    c=login('client@example.test',env);o=login('owner@example.test',env);setup(c,env);uid=c.get('/portal/export').json()['profile']['id']
    assert post(c,'reminders',cadence='daily',agree='yes').status_code==303
    now=datetime.now(a.TZ).replace(hour=10,minute=0,second=0,microsecond=0).astimezone(timezone.utc)
    with a.db(True) as db:assert e.queue(a,db,now)==1
    assert post(c,'checkin',available=30,worked=0,status='planned',blocker='none').status_code==303
    with a.db() as db:assert not e.reminder_allowed(a,db,a.one(db,"SELECT * FROM outbox WHERE kind='companion_reminder'"),now)
    assert intake_post(o,'revoke',user=uid).status_code==303
    with a.db() as db:
        assert a.one(db,"SELECT status FROM outbox WHERE kind='companion_reminder'")[0]=='suppressed'
        assert not a.one(db,'SELECT 1 FROM companion_reminder_prefs WHERE user_id=?',uid)
    assert post(c,'checkin',available=30,worked=0,status='planned',blocker='none').status_code==403
