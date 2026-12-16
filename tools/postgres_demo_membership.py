"""Disposable simulated membership rehearsal; same writer protocol as booking."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from threading import Barrier
from fastapi import HTTPException

from booking_store import postgres_transaction, book_demo_intake, complete_intake, revoke_companion
import demo_membership as demo
from goal_progress import set_completion
import engagement_store as engagement
import memory_store as memory
import onboarding as ob
import companion as cp


def rehearse_demo_membership(control, connect, schema, owner, begins, values, prefs):
    if schema != 'coaching_booking_rehearsal':
        raise ValueError('Unexpected fixture schema.')
    user = control.execute(
        "INSERT INTO users(email,name,password,role,region) VALUES('demo-membership@example.test','Fixture','not-a-login','client','NY') RETURNING id,role"
    ).fetchone()
    uid = user['id']
    end = begins + timedelta(minutes=30)
    slot = control.execute("INSERT INTO slots(starts,ends,kind) VALUES(%s,%s,'discovery') RETURNING id",
                           (begins.isoformat(),end.isoformat())).fetchone()['id']
    now = int(end.timestamp())+1
    with postgres_transaction(control) as store:
        aid = book_demo_intake(store,uid,slot,0,ob.VERSION,now=datetime.now(timezone.utc))
        complete_intake(store,uid,owner,True,now=end)
        ob.save_profile(store,uid,owner,'approve',values,prefs,True,now=end)
        ob.confirm_profile(store,uid,user,'1',str(aid),True,end.date(),now=end)
        control.execute('INSERT INTO companion_consents VALUES(%s,%s,%s)',(uid,cp.VERSION,now))

    def start(store, when, cycle=None):
        return demo.start(store,uid,when,ob.VERSION,cp.VERSION,cycle)

    def race(worker):
        barrier = Barrier(2)
        def attempt(i):
            with connect() as c:
                c.execute('SET search_path TO coaching_booking_rehearsal, pg_catalog')
                barrier.wait(timeout=5)
                with postgres_transaction(c) as store:
                    return worker(store,i)
        with ThreadPoolExecutor(2) as pool:
            return list(pool.map(attempt,(0,1)))

    assert sorted(race(lambda store,_:start(store,now))) == [False,True]
    # Exercise the same goal completion path as the HTTP application.
    with postgres_transaction(control) as store:
        gid = store.one('profile_full',uid)['goal_id']
        assert gid
    assert sorted(race(lambda store,_:set_completion(store,uid,gid,0,1,end.date()))) == [False,True]
    try:
        with postgres_transaction(control) as store:
            assert set_completion(store,uid,gid,0,0,end.date())
            raise RuntimeError('intentional progress rollback')
    except RuntimeError as exc:
        if str(exc) != 'intentional progress rollback':
            raise
    with postgres_transaction(control) as store:
        assert store.one('progress_owned_step',uid,gid,0)['done']==1
        assert not set_completion(store,uid,gid,0,1,end.date())
    assert control.execute('SELECT count(*) AS n FROM companion_step_events WHERE user_id=%s',(uid,)).fetchone()['n']==1
    # Local development mutations share the transaction and privacy fence.
    course = 'rehearsal-course-v1'
    with postgres_transaction(control) as store:
        control.execute('INSERT INTO companion_course_catalog(course,enabled) VALUES(%s,1)',(course,))
        engagement.checkin(store,uid,end.date(),10,0,'planned','time')
        engagement.checkin(store,uid,end.date(),30,15,'worked','none')
        engagement.reminders(store,uid,'weekly',12,3)
        store.execute('outbox','demo-membership@example.test','companion_reminder','Fixture','demo-rehearsal-reminder',0)
    assert sorted(race(lambda store,_:engagement.enroll(store,uid,course))) == [False,True]
    assert sorted(race(lambda store,_:engagement.lesson(store,uid,course,0,1,3))) == [False,True]
    try:
        with postgres_transaction(control) as store:
            engagement.reminders(store,uid,'off')
            raise RuntimeError('intentional reminder rollback')
    except RuntimeError as exc:
        if str(exc) != 'intentional reminder rollback':
            raise
    assert control.execute('SELECT cadence FROM companion_reminder_prefs WHERE user_id=%s',(uid,)).fetchone()['cadence']=='weekly'
    assert control.execute("SELECT status FROM outbox WHERE event_key='demo-rehearsal-reminder'").fetchone()['status']=='queued'
    with postgres_transaction(control) as store:
        engagement.reminders(store,uid,'off')
        engagement.reminders(store,uid,'daily',9,0)
    assert control.execute("SELECT status FROM outbox WHERE event_key='demo-rehearsal-reminder'").fetchone()['status']=='suppressed'
    checkin=control.execute('SELECT available,worked FROM companion_checkins WHERE user_id=%s',(uid,)).fetchall()
    assert len(checkin)==1 and (checkin[0]['available'],checkin[0]['worked'])==(30,15)
    # Structured conversation state and usage limits share the same writer lock.
    quota_day = end.date().isoformat()
    with postgres_transaction(control) as store:
        memory.set_memory(store,uid,True)
        assert memory.remember(store,uid,gid,'next',now)
        memory.save_preferences(store,uid,('warm','brief','example','gentle'))
        memory.save_bookmark(store,uid,gid,'week',now)
        initial = store.one('memory_read',uid)['nonce']
    tickets = race(lambda store,_:memory.reserve(store,uid,quota_day,1,1))
    assert sum(ticket is not None for ticket in tickets)==1
    with postgres_transaction(control) as store:
        assert store.one('memory_global_usage',quota_day)['n']==1
        current = store.one('memory_read',uid)
        assert current['nonce']!=initial and current['goal_id']==gid and current['enabled']==1
        assert memory.reserve(store,uid,quota_day,1,1) is None
        memory.clear_preferences(store,uid)
        assert store.one('memory_read',uid)['nonce']!=current['nonce']
    due = now+demo.PERIOD
    try:
        with postgres_transaction(control) as store:
            assert start(store,due,1)
            raise RuntimeError('intentional simulator rollback')
    except RuntimeError as exc:
        if str(exc) != 'intentional simulator rollback':
            raise
    with postgres_transaction(control) as store:
        assert store.one('demo_membership',uid)['cycle']==1
    assert control.execute('SELECT count(*) AS n FROM companion_charges WHERE user_id=%s',(uid,)).fetchone()['n']==1

    def renewal_or_cancel(store,i):
        if i:
            demo.cancel(store,uid)
            return 'canceled'
        try:
            assert start(store,due,1)
            return 'renewed'
        except HTTPException as exc:
            assert exc.status_code==409
            return 'rejected'
    renewal,cancellation = race(renewal_or_cancel)
    assert cancellation=='canceled' and renewal in ('renewed','rejected')
    with postgres_transaction(control) as store:
        row = store.one('demo_membership',uid)
        assert row['renew']==0
        assert row['cycle']==(2 if renewal=='renewed' else 1)
        assert control.execute('SELECT count(*) AS n FROM companion_charges WHERE user_id=%s',(uid,)).fetchone()['n']==row['cycle']
        try:
            start(store,row['period_end'],row['cycle'])
        except HTTPException as exc:
            assert exc.status_code==409
        else:
            raise AssertionError('Canceled renewal accepted.')
        revoke_companion(store,uid,user,'withdraw')
        try:
            start(store,row['period_end'])
        except HTTPException as exc:
            assert exc.status_code==403
        else:
            raise AssertionError('Withdrawn client activated.')
    assert not control.execute('SELECT 1 FROM companion_consents WHERE user_id=%s',(uid,)).fetchone()
    assert control.execute('SELECT count(*) AS n FROM companion_charges WHERE user_id=%s',(uid,)).fetchone()['n']==row['cycle']
    assert not control.execute('SELECT 1 FROM companion_step_events WHERE user_id=%s',(uid,)).fetchone()
    assert control.execute('SELECT count FROM companion_provider_usage WHERE user_id=%s AND day=%s',(uid,quota_day)).fetchone()['count']==1
    for table in ('companion_checkins','companion_reminder_prefs','companion_course_progress','companion_enrollments','companion_memory','companion_bookmarks','companion_preferences'):
        assert not control.execute(f'SELECT 1 FROM {table} WHERE user_id=%s',(uid,)).fetchone()
    print('PostgreSQL simulator, progress, development replay, reminder rollback, cancellation and withdrawal rehearsal passed.')
