"""Cross-dialect companion access, development reporting and reminder rehearsal."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from threading import Barrier
from zoneinfo import ZoneInfo

from booking_store import postgres_transaction
import companion_access as access
import companion, onboarding, planner, demo_membership, stripe_membership
import engagement, engagement_store, development_reads, goal_progress, roadmap, memory_store
from tools.postgres_connector_rehearsal import fixture_query, denied, NOW, DAY, seed_connector

TZ=ZoneInfo('America/New_York')
CLOCK=datetime.fromtimestamp(NOW,timezone.utc).astimezone(TZ).replace(hour=10,minute=0,second=0,microsecond=0)


def seed(store):
    return seed_connector(store,prefix='development',appointment_year=2028)


def exercise(store,fixture):
    first,second,(own,foreign),(aid,other_aid)=fixture
    q=lambda sql,*args:fixture_query(store,sql,*args)
    assert access.eligible_profile(store,first,NOW,False,False)['goal_id']==own
    assert not access.eligible_profile(store,first,NOW,True,False)
    assert not access.eligible_profile(store,first,NOW+7200,False,False)
    q('UPDATE companion_intakes SET goal_id=? WHERE user_id=?',foreign,first)
    assert not access.eligible_profile(store,first,NOW,False,False)
    denied(lambda:demo_membership.start(store,first,NOW,onboarding.VERSION,companion.VERSION),403)
    denied(lambda:stripe_membership.reserve_checkout(store,{'id':first,'role':'client','region':'NY'},'development-invalid',True,str(stripe_membership.PRICE),NOW),403)
    q('UPDATE companion_intakes SET goal_id=? WHERE user_id=?',own,first)
    # Keep the second profile intact for ongoing isolation checks.
    q('DELETE FROM companion_intakes WHERE user_id=?',second)
    q('UPDATE companion_intakes SET appointment_id=? WHERE user_id=?',other_aid,first)
    assert not access.eligible_profile(store,first,NOW,False,False)
    denied(lambda:onboarding.confirm_profile(store,first,{'id':first,'role':'client'},'1',str(other_aid),True,DAY,datetime.fromtimestamp(NOW,timezone.utc)),404)
    q('UPDATE companion_intakes SET appointment_id=? WHERE user_id=?',aid,first)
    q("INSERT INTO companion_intakes(user_id,appointment_id,version,approved,confirmed,revision,goal_id) VALUES(?,?,?,?,?,1,?)",
      second,other_aid,onboarding.VERSION,NOW-1,NOW-1,foreign)
    assert access.eligible_profile(store,first,NOW,False,False)
    # Intake availability excludes a pending paid hold in one reviewed SELECT.
    start=datetime.fromtimestamp(NOW,timezone.utc)+timedelta(days=1)
    slot=q("INSERT INTO slots(starts,ends,kind) VALUES(?,?,'discovery') RETURNING id",start.isoformat(),(start+timedelta(hours=1)).isoformat()).fetchone()['id']
    assert slot in [r['id'] for r in store.rows('intake_available',datetime.fromtimestamp(NOW,timezone.utc).isoformat())]
    q("INSERT INTO stripe_intake_orders(id,user_id,slot_id,amount,created,expires,status) VALUES('development-hold',?,?,100,?,?,'pending')",first,slot,NOW,NOW+3600)
    assert slot not in [r['id'] for r in store.rows('intake_available',datetime.fromtimestamp(NOW,timezone.utc).isoformat())]
    q("UPDATE stripe_intake_orders SET status='expired' WHERE id='development-hold'")
    assert slot in [r['id'] for r in store.rows('intake_available',datetime.fromtimestamp(NOW,timezone.utc).isoformat())]
    # Report ignores an inconsistent event, including forged latest events on an owned goal.
    assert goal_progress.set_completion(store,first,own,0,1,DAY)
    q('INSERT INTO companion_step_events(user_id,goal_id,ordinal,done,day) VALUES(?,?,0,1,?)',second,own,DAY.isoformat())
    engagement_store.checkin(store,first,DAY,25,12,'worked','time')
    first_report=engagement.report_shared(store,first,DAY)
    assert first_report['completed']==1 and first_report['days']==1 and first_report['minutes']==12
    assert engagement.report_shared(store,second,DAY)['completed']==0
    entry=roadmap.overview_shared(store,first,DAY)[0]
    q("INSERT INTO companion_goal_reviews(goal_id,user_id,reviewed,revision,decision,completed,remaining_minutes) VALUES(?,?,?,1,'keep',0,10)",foreign,first,DAY.isoformat())
    assert roadmap.record_shared(store,first,foreign) is None and roadmap.record_shared(store,second,foreign) is None
    try:
        roadmap.apply_shared(store,second,foreign,DAY,roadmap.overview_shared(store,second,DAY)[0]['token'],'keep')
    except RuntimeError as exc:
        assert 'ownership or revision' in str(exc)
    else:
        raise AssertionError('Legacy foreign review was overwritten.')
    assert q('SELECT user_id FROM companion_goal_reviews WHERE goal_id=?',foreign).fetchone()['user_id']==first
    q('DELETE FROM companion_goal_reviews WHERE goal_id=?',foreign)
    memory_store.set_memory(store,first,True)
    nonce=store.one('memory_read',first)['nonce']
    roadmap.apply_shared(store,first,own,DAY,entry['token'],'replan',30,15,'schedule')
    updated=planner.lookup_shared(store,first,own)
    assert updated['completed']==1 and updated['steps'][0]==entry['goal']['steps'][0] and updated['blocker']=='schedule'
    assert store.one('memory_read',first)['nonce']!=nonce
    try:roadmap.apply_shared(store,first,own,DAY,entry['token'],'keep')
    except RuntimeError:pass
    else:raise AssertionError('Stale roadmap accepted.')
    # Reminder eligibility uses a single supplied time and current opt-in.
    engagement_store.reminders(store,first,'daily',9)
    email=q('SELECT email FROM users WHERE id=?',first).fetchone()['email']
    key=f'companion:{first}:daily:{CLOCK.date().isoformat()}'
    row={'recipient':email,'kind':'companion_reminder','event_key':key}
    assert development_reads.reminder_allowed(store,row,CLOCK,TZ,False,False)
    assert development_reads.queue(store,CLOCK,TZ,False,False)>=1
    assert development_reads.queue(store,CLOCK,TZ,False,False)==0
    assert q('SELECT COUNT(*) AS n FROM outbox WHERE event_key=?',key).fetchone()['n']==1
    q('INSERT INTO suppression(email) VALUES(?)',email)
    assert not development_reads.reminder_allowed(store,row,CLOCK,TZ,False,False)
    q('DELETE FROM suppression WHERE email=?',email)
    engagement_store.checkin(store,first,CLOCK.date(),20,0,'planned','none')
    assert not development_reads.reminder_allowed(store,row,CLOCK,TZ,False,False)
    engagement_store.reminders(store,first,'off')
    assert q('SELECT status FROM outbox WHERE event_key=?',key).fetchone()['status']=='suppressed'
    return own


def rehearse_development(control,connect,schema):
    if schema!='coaching_booking_rehearsal':
        raise ValueError('Unexpected rehearsal schema.')
    with postgres_transaction(control) as store:
        fixture=seed(store)
        own=exercise(store,fixture)
        first=fixture[0]
        token=roadmap.overview_shared(store,first,DAY)[0]['token']
        before=planner.lookup_shared(store,first,own)
    # Simultaneous submissions of one form: exactly one publishes a new revision.
    gate=Barrier(2)
    def apply(_):
        with connect() as c:
            c.execute('SET search_path TO coaching_booking_rehearsal, pg_catalog')
            gate.wait(timeout=5)
            try:
                with postgres_transaction(c) as store:
                    roadmap.apply_shared(store,first,own,DAY,token,'keep')
                return True
            except RuntimeError:
                return False
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(apply,range(2)))==[False,True]
    with postgres_transaction(control) as store:
        assert roadmap.record_shared(store,first,own)['revision']==2
        assert planner.lookup_shared(store,first,own)==before
    print('PostgreSQL shared intake authorization/availability, owned roadmap and progress, reminder deduplication and stale-review race rehearsal passed.')
