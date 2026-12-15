import re
from datetime import timedelta
import app as a, engagement, roadmap, planner, companion
from test_workflows import env, login
from test_companion import setup,post
from test_engagement import post as dev


def state(c):
    data=c.get('/portal/export').json();return data['profile']['id'],data['companion_goals'][0]


def form(c,gid,**kw):
    page=c.get('/development').text
    version=re.search(r'name="goal" value="'+str(gid)+r'"><input type="hidden" name="version" value="([a-f0-9]+)"',page).group(1)
    return {'goal':gid,'version':version,'decision':'replan','days':30,'minutes':15,'blocker':'schedule','confirm':'yes',**kw}


def test_replan_preserves_progress_and_rejects_replay(env):
    c=login('client@example.test',env);setup(c,env);uid,g=state(c);gid=g['id']
    assert post(c,'goal_step',goal=gid,ordinal=0,done=1).status_code==303
    _,before=state(c);day=engagement.today(a);fields=form(c,gid)
    assert dev(c,'review',**fields).status_code==303
    _,after=state(c);assert after['completed']==1 and after['steps'][0]==before['steps'][0] and after['created']==before['created']
    assert (after['days'],after['minutes'],after['blocker'],after['due'])==(30,15,'schedule',(day+timedelta(days=29)).isoformat())
    assert after['steps'][-1]['due']==after['due']
    assert dev(c,'review',**fields).status_code==409
    export=c.get('/portal/export').json();assert export['companion_goal_reviews'][0]['revision']==1 and len(export['companion_step_events'])==1
    assert 'I will not change your plan without your confirmation' in post(c,'chat',message='Can we revise my plan?').text


def test_monthly_review_and_keep(env):
    c=login('client@example.test',env);setup(c,env);uid,g=state(c);gid=g['id'];day=engagement.today(a)
    with a.db(True) as db:
        db.execute('UPDATE companion_goals SET created=? WHERE id=?',((day-timedelta(days=31)).isoformat(),gid))
        db.execute('INSERT INTO companion_checkins VALUES(?,?,?,?,?,?)',(uid,(day-timedelta(days=15)).isoformat(),30,20,'worked','none'))
        assert roadmap.overview(db,uid,day)[0]['due_now']
        assert engagement.report(db,uid,day)['minutes']==0 and engagement.report(db,uid,day,30)['minutes']==20
    _,before=state(c);assert 'Review due' in c.get('/development').text
    assert dev(c,'review',**form(c,gid,decision='keep')).status_code==303
    assert state(c)[1]==before
    with a.db() as db:
        row=roadmap.overview(db,uid,day)[0];assert not row['due_now'] and row['review_due']==(day+timedelta(days=30)).isoformat()


def test_invalid_and_stale_review(env):
    c=login('client@example.test',env);setup(c,env);uid,g=state(c);gid=g['id']
    with a.db(True) as db:db.execute("UPDATE companion_goals SET domain='career' WHERE id=?",(gid,))
    fields=form(c,gid)
    assert dev(c,'review',**{**fields,'confirm':'no'}).status_code==400
    assert dev(c,'review',**{**fields,'days':7,'minutes':15}).status_code==400
    assert dev(c,'review',**{**fields,'minutes':16}).status_code==400
    assert post(c,'goal_step',goal=gid,ordinal=0,done=1).status_code==303
    assert dev(c,'review',**fields).status_code==409
    assert not c.get('/portal/export').json()['companion_goal_reviews']
    with a.db(True) as db:db.execute('UPDATE companion_steps SET done=1 WHERE goal_id=?',(gid,))
    assert 'All milestones complete' in c.get('/development').text


def test_review_isolation_expiry_and_withdrawal(env):
    c=login('client@example.test',env);setup(c,env);other=login('other@example.test',env);o=login('owner@example.test',env);uid,g=state(c);gid=g['id'];fields=form(c,gid)
    assert dev(other,'review',**fields).status_code==403
    with a.db(True) as db:
        oid=a.scalar(db,"SELECT id FROM users WHERE email='other@example.test'")
        foreign=planner.make_plan(db,oid,'routine',30,30,engagement.today(a))
    assert dev(c,'review',**{**fields,'goal':foreign}).status_code==404
    assert dev(c,'review',**fields).status_code==303
    assert not other.get('/portal/export').json()['companion_goal_reviews']
    assert '30-day roadmap review' not in o.get('/development/admin').text
    with a.db(True) as db:db.execute('UPDATE companion_memberships SET period_end=0 WHERE user_id=?',(uid,))
    assert dev(c,'review',**fields).status_code==403
    assert post(c,'withdraw').status_code==303
    assert not c.get('/portal/export').json()['companion_goal_reviews']
