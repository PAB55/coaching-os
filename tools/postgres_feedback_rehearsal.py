"""Shared feedback operations on the parent's disposable PostgreSQL fixture."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Barrier

from booking_store import postgres_transaction, revoke_companion
import coaching_feedback as feedback
import engagement_store as engagement
import planner
import goal_progress
import progress_insights
import coaching_outcomes

DAY = date(2030, 1, 20)


def rehearse_feedback(control, connect, schema):
    if schema != 'coaching_booking_rehearsal':
        raise ValueError('Unexpected rehearsal schema.')
    clients = [control.execute("INSERT INTO users(email,name,password,role) VALUES(%s,'Feedback fixture','not-a-login','client') RETURNING id,role",
                               (f'feedback-rehearsal-{i}@example.test',)).fetchone() for i in (1, 2)]
    first, second = (c['id'] for c in clients)

    def ctx(uid, gid, day):
        return feedback.context(uid, day, [{'id':gid, 'block':15}], {'available':15,'blocker':'time'},
                                'deadline', 'Synthetic adjustment', [1,1], alternative=True)

    def record(store, uid, gid, day, rating='helpful', tactic='primary_v1'):
        current = ctx(uid, gid, day)
        feedback.save_shared(store, uid, day, current, current['token'], rating, tactic)

    def race(workers):
        gate = Barrier(len(workers))
        def attempt(worker):
            with connect() as c:
                c.execute('SET search_path TO coaching_booking_rehearsal, pg_catalog')
                gate.wait(timeout=5)
                with postgres_transaction(c) as store:
                    return worker(store)
        with ThreadPoolExecutor(len(workers)) as pool:
            return list(pool.map(attempt, workers))

    with postgres_transaction(control) as store:
        goal, foreign = [planner.make_plan_shared(store, u, 'career', 30, 15, DAY-timedelta(days=15))
                         for u in (first,second)]
        for uid in (first,second):
            for offset in (-15,-14,-13,-2,-1,0,1):
                engagement.checkin(store, uid, DAY+timedelta(days=offset), 15, 0, 'planned', 'time')
        # Read the same goal/milestone and check-in models consumed by the SQLite app.
        assert planner.lookup_shared(store,first,foreign) is None
        assert planner.lookup_shared(store,second,goal) is None
        initial=planner.goals_shared(store,first)
        assert len(initial)==1 and initial[0]['id']==goal and initial[0]['total']==6 and initial[0]['percent']==0
        assert [step['ordinal'] for step in initial[0]['steps']]==list(range(6))
        assert goal_progress.set_completion(store,first,goal,0,1,DAY)
        updated=planner.lookup_shared(store,first,goal)
        assert updated['completed']==1 and updated['percent']==17 and updated['steps'][0]['done']==1
        assert planner.lookup_shared(store,second,foreign)['completed']==0
        engagement.checkin(store,first,DAY-timedelta(days=1),15,5,'worked','time')
        engagement.checkin(store,first,DAY,15,0,'finished','time')
        insights=progress_insights.review_shared(store,first,DAY)
        assert insights['recent']=={'days':3,'minutes':5} and insights['prior']=={'days':1,'minutes':0}
        assert not insights['comparable'] and insights['recurring'][0]['days']==3
        assert coaching_outcomes.review_shared(store,first,DAY)==[{'blocker':'time','observations':3,'followup':2,'worked':1,'finished':1,'missing':1}]
        assert progress_insights.review_shared(store,second,DAY)['recent']['minutes']==0
        print('PostgreSQL owner-scoped goal/milestone snapshot and check-in observations rehearsal passed.')
        record(store, first, goal, DAY-timedelta(days=14), 'not_helpful', 'alternative_v1')
        record(store, first, goal, DAY-timedelta(days=13))
        record(store, first, goal, DAY)
        record(store, first, goal, DAY, 'not_helpful', 'alternative_v1')
        record(store, second, foreign, DAY)
        record(store, first, goal, DAY+timedelta(days=1))
        assert feedback.summary_shared(store,first,DAY)=={'time':{'not_tried':0,'helpful':1,'not_helpful':1}}
        assert feedback.prior_for_goal_shared(store,first,DAY,[{'id':goal}])=={'time':{'not_tried':0,'helpful':1,'not_helpful':1}}
        assert feedback.tactic_summary_shared(store,first,DAY)=={'time':{
            'primary_v1':{'not_tried':0,'helpful':1,'not_helpful':0},
            'alternative_v1':{'not_tried':0,'helpful':0,'not_helpful':1}}}
        assert feedback.summary_shared(store,second,DAY)=={'time':{'not_tried':0,'helpful':1,'not_helpful':0}}
        assert feedback.prior_for_goal_shared(store,first,DAY,[{'id':foreign}])=={}
        before=feedback.export_shared(store,first)
        assert len(before)==4 and all(r['goal_id']==goal and 'token' not in r for r in before)
        for foreign_day in (DAY, DAY-timedelta(days=1)):
            try:
                record(store,first,foreign,foreign_day)
            except RuntimeError as exc:
                assert str(exc)=='Recommendation changed. Reload before submitting feedback.'
            else:
                raise AssertionError('Foreign feedback accepted.')
        assert feedback.export_shared(store,first)==before
        feedback.assert_integrity_shared(store)
    # Emulate the legacy inconsistency admitted by the two separate foreign keys.
    control.execute("INSERT INTO companion_coaching_feedback(user_id,day,goal_id,blocker,rating,token,tactic) VALUES(%s,%s,%s,'time','not_helpful','synthetic','alternative_v1')",
                    (first,(DAY-timedelta(days=2)).isoformat(),foreign))
    with postgres_transaction(control) as store:
        assert feedback.export_shared(store,first)==before
        assert feedback.prior_for_goal_shared(store,first,DAY,[{'id':foreign}])=={}
        assert feedback.summary_shared(store,first,DAY)['time']['not_helpful']==1
        try:feedback.assert_integrity_shared(store)
        except ValueError as exc:assert str(exc)=='Feedback goal ownership integrity check failed.'
        else:raise AssertionError('Legacy mismatch was not detected.')
    try:
        with postgres_transaction(control) as store:
            feedback.delete_shared(store,first)
            assert feedback.export_shared(store,first)==[]
            raise RuntimeError('intentional feedback deletion rollback')
    except RuntimeError as exc:
        if str(exc)!='intentional feedback deletion rollback':raise
    with postgres_transaction(control) as store:
        assert feedback.export_shared(store,first)==before
        assert len(feedback.export_shared(store,second))==1
        feedback.delete_shared(store,first)
        assert feedback.export_shared(store,first)==[]
        assert len(feedback.export_shared(store,second))==1
        feedback.assert_integrity_shared(store)
        assert not control.execute('SELECT 1 FROM companion_coaching_feedback WHERE user_id=%s',(first,)).fetchone()
    print('PostgreSQL feedback attribution, prior windows, ownership, legacy exclusion, export and rollback rehearsal passed.')

    # Two competing valid same-day submissions serialize and replace one row.
    def submit(rating, tactic):
        def write(store):
            record(store,first,goal,DAY,rating,tactic)
            return 'saved'
        return write
    assert race((submit('helpful','primary_v1'), submit('not_helpful','alternative_v1')))==['saved','saved']
    with postgres_transaction(control) as store:
        rows=feedback.export_shared(store,first)
        assert len(rows)==1 and rows[0]['goal_id']==goal
        assert (rows[0]['rating'],rows[0]['tactic']) in (('helpful','primary_v1'),('not_helpful','alternative_v1'))
    # A withdrawal and a feedback write compete on the same global writer lock;
    # no possible commit order can leave a feedback row after withdrawal.
    def withdraw(store):
        revoke_companion(store, first, clients[0], 'withdraw')
        return 'withdrawn'
    def submit_stale(store):
        try:record(store,first,goal,DAY)
        except RuntimeError as exc:
            assert str(exc)=='Recommendation changed. Reload before submitting feedback.'
            return 'stale'
        return 'saved'
    withdrawn,saved=race((withdraw,submit_stale))
    assert withdrawn=='withdrawn' and saved in ('saved','stale')
    with postgres_transaction(control) as store:
        assert submit_stale(store)=='stale'
        assert feedback.export_shared(store,first)==[]
        assert len(feedback.export_shared(store,second))==1
        feedback.assert_integrity_shared(store)
    assert not control.execute('SELECT 1 FROM companion_coaching_feedback WHERE user_id=%s',(first,)).fetchone()
    print('PostgreSQL competing feedback writers, withdrawal race, stale replay and scoped retention passed.')
