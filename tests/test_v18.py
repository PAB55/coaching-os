from datetime import timedelta
import app as a, guidance, engagement, planner, companion
from test_workflows import env, login
from test_companion import setup,post
from test_engagement import post as dev


def test_priority_comparison_rules_and_zero_budget(env):
    c=login('client@example.test',env);setup(c,env)
    with a.db(True) as db:
        uid=a.scalar(db,"SELECT id FROM users WHERE email='client@example.test'"); day=engagement.today(a)
        db.execute("UPDATE companion_goals SET domain='career' WHERE user_id=?",(uid,))
        db.execute('UPDATE companion_steps SET due=? WHERE goal_id IN (SELECT id FROM companion_goals WHERE user_id=?)',((day-timedelta(days=1)).isoformat(),uid))
        gid=planner.make_plan(db,uid,'routine',14,30,day)
        other=a.scalar(db,"SELECT id FROM users WHERE email='other@example.test'")
        planner.make_plan(db,other,'business',14,30,day)
        # Ensure a short daily budget cannot be mistaken for enough time to finish.
        rows=guidance.choices(db,uid,day,15,'deadline')
        assert len(rows)==2 and rows[0]['overdue'] and not rows[0]['fits'] and rows[0]['block']==15
        rows=guidance.choices(db,uid,day,15,'fit');assert rows[0]['id']==gid and rows[0]['fits']
        assert guidance.choices(db,uid,day,15,'short')[0]['id']==gid
        assert all(x['block']==0 and not x['fits'] for x in guidance.choices(db,uid,day,0))
        db.execute('UPDATE companion_steps SET done=1 WHERE goal_id=?',(gid,))
        assert len(guidance.choices(db,uid,day,15))==1
    assert dev(c,'checkin',available=0,worked=0,status='planned',blocker='none').status_code==303
    assert 'no available time today' in post(c,'chat',message='Compare my goals').text
    page=c.get('/development?strategy=fit');assert page.status_code==200 and 'No time available' in page.text
    assert 'Launch a business project' not in page.text
    assert c.get('/development?strategy=unknown').status_code==400


def test_learning_recommendation_visibility_progress_and_isolation(env):
    c=login('client@example.test',env);o=login('owner@example.test',env);other=login('other@example.test',env)
    assert 'Suggested learning for you' not in c.get('/development').text
    assert post(c,'chat',message='Which course should I take?').status_code==403
    setup(c,env)
    for key in ('career-v1','weekly-v1','project-v1'):
        assert dev(o,'publish',course=key,enabled=1,reviewed='yes').status_code==303
    with a.db(True) as db:
        uid=a.scalar(db,"SELECT id FROM users WHERE email='client@example.test'")
        db.execute("UPDATE companion_goals SET domain='career' WHERE user_id=?",(uid,))
        assert [r['course'] for r in guidance.learning(db,uid)]==['career-v1']
    assert 'The next unfinished lesson is Define your target' in post(c,'chat',message='Which course should I take?').text
    assert dev(c,'enroll',course='weekly-v1').status_code==303
    assert dev(c,'lesson',course='weekly-v1',lesson=0,done=1).status_code==303
    with a.db() as db:
        result=guidance.learning(db,uid);assert result[0]['course']=='weekly-v1' and result[0]['lesson']=='Budget time'
        oid=a.scalar(db,"SELECT id FROM users WHERE email='other@example.test'");assert guidance.learning(db,oid)==[]
    assert 'Next lesson: Budget time' in c.get('/development').text
    for i in (1,2):assert dev(c,'lesson',course='weekly-v1',lesson=i,done=1).status_code==303
    with a.db() as db:assert [r['course'] for r in guidance.learning(db,uid)]==['career-v1']
    assert dev(o,'publish',course='career-v1',enabled=0).status_code==303
    assert 'There is no unfinished matching learning program' in post(c,'chat',message='Which course should I take?').text
    assert 'Suggested learning for you' not in other.get('/development').text
    assert post(c,'withdraw').status_code==303
    assert post(c,'chat',message='Which course should I take?').status_code==403
    assert 'Suggested learning for you' not in c.get('/development').text


def test_comparison_chat_is_read_only_and_scope_gated(env):
    c=login('client@example.test',env);setup(c,env)
    before=c.get('/portal/export').json()['companion_goals']
    answer=post(c,'chat',message='Which goal should I prioritize?');assert answer.status_code==200 and 'the choice is yours' in answer.text
    assert before==c.get('/portal/export').json()['companion_goals']
    assert companion.BOUNDARY in post(c,'chat',message='Compare my goals for treating my depression').text
    assert companion.CRISIS in post(c,'chat',message='Compare my goals I want to die').text
    with a.db(True) as db:db.execute('UPDATE companion_memberships SET period_end=0')
    assert post(c,'chat',message='Compare my goals').status_code==403
