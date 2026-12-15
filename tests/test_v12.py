import time
from datetime import datetime,timedelta,timezone
import app as a
import continuity as ct
import intelligence as ai
import engagement as e
from test_workflows import env,login
from test_companion import setup,post
from test_onboarding import intake_post
from test_intelligence import config
from test_engagement import post as dev

def test_bookmark_lifecycle_resume_and_isolation(env):
    c=login('client@example.test',env);other=login('other@example.test',env);owner=login('owner@example.test',env)
    assert post(c,'bookmark_save',goal=1,focus='next',agree='yes').status_code==403
    setup(c,env);data=c.get('/portal/export').json();uid=data['profile']['id'];gid=data['companion_goals'][0]['id']
    assert post(c,'bookmark_save',goal=gid,focus='week').status_code==400
    assert post(c,'bookmark_save',goal=gid,focus='diagnosis',agree='yes').status_code==400
    assert post(c,'bookmark_save',goal=gid,focus='progress',agree='yes').status_code==303
    assert 'You saved this focus: Review progress' in post(c,'chat',message='Where did we leave off?').text
    assert post(c,'goal_step',goal=gid,ordinal=0,done='1').status_code==303
    assert '1 of 6 milestones complete' in post(c,'chat',message='Resume my saved focus').text
    assert not other.get('/portal/export').json()['companion_bookmarks']
    assert 'Review progress' not in owner.get('/companion/admin').text
    assert post(other,'bookmark_delete',goal=gid).status_code==303
    assert c.get('/portal/export').json()['companion_bookmarks'][0]['focus']=='progress'
    assert post(c,'bookmark_delete',goal=gid).status_code==303
    assert 'No saved conversation focus yet' in post(c,'chat',message='Where did we leave off?').text
    assert post(c,'bookmark_save',goal=gid,focus='week',agree='yes').status_code==303
    with a.db(True) as db:
        db.execute('UPDATE companion_bookmarks SET updated=? WHERE user_id=?',(int(time.time())-ct.TTL-1,uid))
        assert not ct.entries(db,uid,int(time.time()));ai.prune(db,int(time.time()));assert not a.one(db,'SELECT 1 FROM companion_bookmarks WHERE user_id=?',uid)
    assert post(c,'bookmark_save',goal=gid,focus='next',agree='yes').status_code==303
    assert post(c,'clear').status_code==303
    assert not c.get('/portal/export').json()['companion_bookmarks']
    assert post(c,'bookmark_save',goal=gid,focus='next',agree='yes').status_code==303
    assert intake_post(owner,'revoke',user=uid).status_code==303
    assert not c.get('/portal/export').json()['companion_bookmarks']

def test_bookmark_provider_context_and_stale_response(env,monkeypatch):
    config(monkeypatch);c=login('client@example.test',env);setup(c,env);data=c.get('/portal/export').json();uid=data['profile']['id'];gid=data['companion_goals'][0]['id']
    assert post(c,'bookmark_save',goal=gid,focus='breakdown',agree='yes').status_code==303
    def generate(text,ctx):
        assert ctx['saved_focus']=={'focus':'breakdown'}
        return 'ok','Try a short synthetic checklist.'
    monkeypatch.setattr(ai,'generate',generate)
    assert 'Try a short synthetic checklist' in post(c,'chat',message='Resume my saved focus',generate='yes').text
    def stale(text,ctx):
        with a.db(True) as db:ct.delete(db,uid,gid)
        return 'ok','STALE SYNTHETIC RESPONSE'
    monkeypatch.setattr(ai,'generate',stale)
    r=post(c,'chat',message='Resume my saved focus',generate='yes');assert r.status_code==409 and 'STALE SYNTHETIC RESPONSE' not in r.text

def test_reminder_local_schedule_and_delivery_recheck(env):
    c=login('client@example.test',env);setup(c,env);uid=c.get('/portal/export').json()['profile']['id']
    assert dev(c,'reminders',cadence='daily',agree='yes',hour=21).status_code==400
    assert dev(c,'reminders',cadence='weekly',agree='yes',hour=14,weekday=6).status_code==303
    assert c.get('/portal/export').json()['companion_reminders']==[{'cadence':'weekly','hour':14,'weekday':6}]
    local=datetime.now(a.TZ).replace(hour=14,minute=0,second=0,microsecond=0)
    # Choose today's weekday for membership's real current period; test incorrect weekday separately.
    assert dev(c,'reminders',cadence='weekly',agree='yes',hour=14,weekday=(local.weekday()+1)%7).status_code==303
    with a.db(True) as db:assert e.queue(a,db,local.astimezone(timezone.utc))==0
    assert dev(c,'reminders',cadence='weekly',agree='yes',hour=14,weekday=local.weekday()).status_code==303
    with a.db(True) as db:
        assert e.queue(a,db,(local-timedelta(hours=1)).astimezone(timezone.utc))==0
        now=local.astimezone(timezone.utc);assert e.queue(a,db,now)==1;assert e.queue(a,db,now)==0
        row=a.one(db,"SELECT * FROM outbox WHERE kind='companion_reminder'");assert e.reminder_allowed(a,db,row,now)
        assert not e.reminder_allowed(a,db,row,(local+timedelta(hours=7)).astimezone(timezone.utc))
    assert dev(c,'reminders',cadence='weekly',agree='yes',hour=15,weekday=local.weekday()).status_code==303
    with a.db() as db:assert not e.reminder_allowed(a,db,a.one(db,"SELECT * FROM outbox WHERE kind='companion_reminder'"),now)
    assert dev(c,'reminders',cadence='off').status_code==303
    assert not c.get('/portal/export').json()['companion_reminders']
