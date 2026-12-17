"""Run actual shared booking code against a disposable PostgreSQL CI database.
Never point this program at an existing owner or production database.
"""
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from pathlib import Path
from threading import Barrier
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from booking_store import book, postgres_transaction, transition, mark_cancelled_refunds, reserve_intake, finalize_paid_intake, book_demo_intake, complete_intake, revoke_companion
from availability import add_shared, remove_shared, Conflict
from fastapi import HTTPException
import onboarding as ob


def main():
    import psycopg
    from psycopg.rows import dict_row
    # Dedicated loopback CI database and explicitly disposable identity only.
    if os.getenv('COACH_POSTGRES_REHEARSAL')!='disposable-fixture-only':
        raise SystemExit('Explicit disposable fixture authorization required.')
    port=int(os.environ['PGPORT'])
    def connect():
        return psycopg.connect(host='127.0.0.1',port=port,dbname='coaching_fixture',user='fixture',password='disposable-fixture-only',autocommit=True,row_factory=dict_row,connect_timeout=5)
    schema='coaching_booking_rehearsal'
    with connect() as control:
        # Never reuse a pre-existing schema or a populated application database.
        if control.execute("SELECT 1 FROM pg_namespace WHERE nspname NOT IN ('public','information_schema') AND nspname NOT LIKE 'pg_%' LIMIT 1").fetchone() or control.execute("SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relkind IN ('r','p') LIMIT 1").fetchone():
            raise RuntimeError('Database must be disposable and empty.')
        control.execute('CREATE SCHEMA '+schema)
        try:
            control.execute('SET search_path TO '+schema+', pg_catalog')
            control.execute((ROOT/'deploy/postgres/schema.sql').read_text())
            from postgres_auth_rehearsal import rehearse_auth
            rehearse_auth(control, connect, schema)
            from postgres_feedback_rehearsal import rehearse_feedback
            rehearse_feedback(control, connect, schema)
            u=control.execute("INSERT INTO users(email,name,password,role) VALUES('client@example.test','Fixture','not-a-login','client') RETURNING id,email").fetchone()
            control.execute("INSERT INTO agreements VALUES(1,'fixture','fixture')")
            control.execute('INSERT INTO acceptances(user_id,version) VALUES(%s,1)',(u['id'],))
            program=control.execute("INSERT INTO programs(name,description,price,credits,cadence) VALUES('Fixture','Fixture',100,1,'one-time') RETURNING id").fetchone()['id']
            p=control.execute("INSERT INTO purchases(user_id,program_id,amount,credits,status,event_id) VALUES(%s,%s,100,1,'paid','fixture-event') RETURNING id",(u['id'],program)).fetchone()['id']
            start=datetime.now(timezone.utc)+timedelta(days=60)
            slots=[]
            for offset in (0,30,120):
                s=start+timedelta(minutes=offset)
                slots.append(control.execute("INSERT INTO slots(starts,ends,kind) VALUES(%s,%s,'session') RETURNING id",(s.isoformat(),(s+timedelta(hours=1)).isoformat())).fetchone()['id'])
            def count(table):
                # Only internal fixed table names.
                assert table in ('appointments','outbox')
                return control.execute('SELECT count(*) AS n FROM '+table).fetchone()['n']
            for indices,expected in [((0,0),[200,409]),((0,1),[200,409]),((0,2),[200,403])]:
                barrier=Barrier(2)
                def attempt(index):
                    with connect() as c:
                        c.execute('SET search_path TO '+schema+', pg_catalog')
                        barrier.wait(timeout=5)
                        try:
                            with postgres_transaction(c) as store:book(store,slots[index],u=u,purchase=p)
                            return 200
                        except HTTPException as exc:return exc.status_code
                with ThreadPoolExecutor(2) as pool:
                    assert sorted(pool.map(attempt,indices))==sorted(expected)
                assert count('appointments')==count('outbox')==1
                control.execute('DELETE FROM appointments')
                control.execute('DELETE FROM outbox')
            with connect() as c:
                c.execute('SET search_path TO '+schema+', pg_catalog')
                try:
                    with postgres_transaction(c) as store:
                        book(store,slots[0],u=u,purchase=p)
                        raise RuntimeError('intentional rollback')
                except RuntimeError as exc:
                    if str(exc)!='intentional rollback':raise
            assert count('appointments')==count('outbox')==0
            control.execute("INSERT INTO stripe_intake_orders(id,user_id,slot_id,amount,created,expires,status) VALUES('fixture-hold',%s,%s,100,1,2,'pending')",(u['id'],slots[1]))
            with connect() as c:
                c.execute('SET search_path TO '+schema+', pg_catalog')
                try:
                    with postgres_transaction(c) as store:book(store,slots[0],u=u,purchase=p)
                except HTTPException as exc:assert exc.status_code==409
                else:raise AssertionError('Payment hold ignored.')
            assert count('appointments')==count('outbox')==0
            control.execute("UPDATE stripe_intake_orders SET status='expired' WHERE id='fixture-hold'")
            with connect() as c:
                c.execute('SET search_path TO '+schema+', pg_catalog')
                with postgres_transaction(c) as store:
                    aid=book(store,slots[0],u=u,purchase=p)
                    assert aid>0
            assert count('appointments')==count('outbox')==1
            # Cancellation and both refund ledgers must commit together.
            control.execute("INSERT INTO companion_intake_payments(appointment_id,user_id,amount,created) VALUES(%s,%s,99,1)",(aid,u['id']))
            control.execute("INSERT INTO stripe_intake_orders(id,user_id,slot_id,appointment_id,amount,created,expires,status) VALUES('fixture-paid',%s,%s,%s,99,1,2,'booked')",(u['id'],slots[0],aid))
            owner=control.execute("INSERT INTO users(email,name,password,role) VALUES('owner@example.test','Owner','not-a-login','owner') RETURNING id,role").fetchone()
            with connect() as c:
                c.execute('SET search_path TO '+schema+', pg_catalog')
                try:
                    with postgres_transaction(c) as store:
                        transition(store,aid,owner,'cancel',now=10)
                        raise RuntimeError('intentional cancellation rollback')
                except RuntimeError as exc:
                    if str(exc)!='intentional cancellation rollback':raise
            assert control.execute("SELECT status FROM appointments WHERE id=%s",(aid,)).fetchone()['status']=='booked'
            assert control.execute("SELECT refunded FROM companion_intake_payments WHERE appointment_id=%s",(aid,)).fetchone()['refunded'] is None
            assert control.execute("SELECT status FROM stripe_intake_orders WHERE id='fixture-paid'").fetchone()['status']=='booked'
            with connect() as c:
                c.execute('SET search_path TO '+schema+', pg_catalog')
                with postgres_transaction(c) as store:
                    transition(store,aid,owner,'cancel',now=20)
                    mark_cancelled_refunds(store,aid,now=30)
                    second=book(store,slots[1],u=u,purchase=p)
            assert control.execute("SELECT refunded FROM companion_intake_payments WHERE appointment_id=%s",(aid,)).fetchone()['refunded']==20
            assert control.execute("SELECT status FROM stripe_intake_orders WHERE id='fixture-paid'").fetchone()['status']=='refund_due'
            barrier=Barrier(2)
            def finish(action):
                with connect() as c:
                    c.execute('SET search_path TO '+schema+', pg_catalog')
                    barrier.wait(timeout=5)
                    try:
                        with postgres_transaction(c) as store:transition(store,second,owner,action)
                        return 200
                    except HTTPException as exc:return exc.status_code
            with ThreadPoolExecutor(2) as pool:
                assert sorted(pool.map(finish,('cancel','complete')))==[200,409]
            print('PostgreSQL shared cancellation, refund rollback, credit reuse and completion race rehearsal passed.')
            print('PostgreSQL shared booking concurrency, atomic rollback and payment hold rehearsal passed.')
            # Competing checkout holds and verified payment application, using real runtime code.
            clients=[control.execute("INSERT INTO users(email,name,password,role) VALUES(%s,'Intake fixture','not-a-login','client') RETURNING id",(f'intake{i}@example.test',)).fetchone()['id'] for i in range(2)]
            intake_slots=[]
            for offset in (360,390):
                t=start+timedelta(minutes=offset)
                intake_slots.append(control.execute("INSERT INTO slots(starts,ends,kind) VALUES(%s,%s,'discovery') RETURNING id",(t.isoformat(),(t+timedelta(hours=1)).isoformat())).fetchone()['id'])
            barrier=Barrier(2)
            def reserve(i):
                with connect() as c:
                    c.execute('SET search_path TO '+schema+', pg_catalog')
                    barrier.wait(timeout=5)
                    try:
                        with postgres_transaction(c) as store:reserve_intake(store,clients[i],intake_slots[i],9900,f'intake-{i}')
                        return 200
                    except HTTPException as exc:return exc.status_code
            with ThreadPoolExecutor(2) as pool:assert sorted(pool.map(reserve,(0,1)))==[200,409]
            order=control.execute("SELECT * FROM stripe_intake_orders WHERE status='pending'").fetchone()
            loser=clients[1] if order['user_id']==clients[0] else clients[0]
            with connect() as c:
                c.execute('SET search_path TO '+schema+', pg_catalog')
                try:
                    with postgres_transaction(c) as store:book_demo_intake(store,loser,intake_slots[0],0,'fixture')
                except HTTPException as exc:assert exc.status_code==409
                else:raise AssertionError('Demo booking ignored checkout hold.')
                try:
                    with postgres_transaction(c) as store:
                        assert finalize_paid_intake(store,order['id'],'pi_fixture','fixture')=='booked'
                        raise RuntimeError('intake rollback')
                except RuntimeError as exc:
                    if str(exc)!='intake rollback':raise
                assert control.execute('SELECT status FROM stripe_intake_orders WHERE id=%s',(order['id'],)).fetchone()['status']=='pending'
                assert not control.execute('SELECT 1 FROM companion_intakes WHERE user_id=%s',(order['user_id'],)).fetchone()
            barrier=Barrier(2)
            def payment(_):
                with connect() as c:
                    c.execute('SET search_path TO '+schema+', pg_catalog')
                    barrier.wait(timeout=5)
                    with postgres_transaction(c) as store:return finalize_paid_intake(store,order['id'],'pi_fixture','fixture')
            with ThreadPoolExecutor(2) as pool:assert list(pool.map(payment,(0,1)))==['booked','booked']
            assert control.execute('SELECT count(*) AS n FROM companion_intakes WHERE user_id=%s',(order['user_id'],)).fetchone()['n']==1
            assert control.execute("SELECT count(*) AS n FROM audit WHERE action='stripe_test_intake_booked'").fetchone()['n']==1
            print('PostgreSQL intake hold race, cross-mode exclusion, payment rollback and replay rehearsal passed.')
            # Availability and attendance share the same schedule lock as checkout.
            future=start+timedelta(days=30)
            local=future.astimezone(ZoneInfo('America/New_York')).replace(tzinfo=None,hour=9,minute=0,second=0,microsecond=0)
            local_text=local.isoformat(timespec='minutes')
            with connect() as c:
                c.execute('SET search_path TO '+schema+', pg_catalog')
                with postgres_transaction(c) as store:
                    assert add_shared(store,local_text,'discovery','1',ZoneInfo('America/New_York'),datetime.now(timezone.utc))==1
            utc=local.replace(tzinfo=ZoneInfo('America/New_York')).astimezone(timezone.utc)
            sid=control.execute('SELECT id FROM slots WHERE starts=%s',(utc.isoformat(),)).fetchone()['id']
            # A separate synthetic client avoids the preceding paid intake fixture.
            participant=control.execute("INSERT INTO users(email,name,password,role) VALUES('availability@example.test','Fixture','not-a-login','client') RETURNING id,role").fetchone()
            barrier=Barrier(2)
            def availability_race(action):
                with connect() as c:
                    c.execute('SET search_path TO '+schema+', pg_catalog')
                    barrier.wait(timeout=5)
                    try:
                        with postgres_transaction(c) as store:
                            if action=='withdraw':remove_shared(store,sid,datetime.now(timezone.utc))
                            else:book_demo_intake(store,participant['id'],sid,0,'fixture')
                        return 200
                    except Conflict:return 409
                    except HTTPException as exc:return exc.status_code
            with ThreadPoolExecutor(2) as pool:assert sorted(pool.map(availability_race,('withdraw','book')))==[200,409]
            closed=control.execute('SELECT closed FROM slots WHERE id=%s',(sid,)).fetchone()['closed']
            booked=control.execute("SELECT count(*) AS n FROM appointments WHERE slot_id=%s AND status='booked'",(sid,)).fetchone()['n']
            assert closed+booked==1
            with connect() as c:
                c.execute('SET search_path TO '+schema+', pg_catalog')
                with postgres_transaction(c) as store:
                    if closed:
                        assert add_shared(store,local_text,'discovery','1',ZoneInfo('America/New_York'),datetime.now(timezone.utc))==1
                        attendance_id=book_demo_intake(store,participant['id'],sid,0,'fixture')
                    else:attendance_id=store.one('intake_profile',participant['id'])['appointment_id']
                    try:complete_intake(store,participant['id'],owner,True,now=utc)
                    except HTTPException as exc:assert exc.status_code==409
                    else:raise AssertionError('Future attendance accepted.')
            barrier=Barrier(2)
            def attendance_race(action):
                with connect() as c:
                    c.execute('SET search_path TO '+schema+', pg_catalog')
                    barrier.wait(timeout=5)
                    try:
                        with postgres_transaction(c) as store:
                            if action=='complete':complete_intake(store,participant['id'],owner,True,now=utc+timedelta(minutes=30))
                            else:transition(store,attendance_id,participant,'cancel')
                        return 200
                    except HTTPException as exc:return exc.status_code
            with ThreadPoolExecutor(2) as pool:assert sorted(pool.map(attendance_race,('complete','cancel')))==[200,409]
            print('PostgreSQL availability withdrawal/booking and attendance/cancellation races passed.')
            # The paid intake fixture is still booked. Approve and confirm its
            # profile using the exact same functions as the local HTTP routes.
            client=control.execute('SELECT id,role FROM users WHERE id=%s',(order['user_id'],)).fetchone()
            values=dict(domain='routine',days=14,minutes=30,blocker='schedule',style='structured',cadence='weekly')
            prefs=dict(tone='warm',detail='brief',format='example',accountability='gentle')
            with connect() as c:
                c.execute('SET search_path TO '+schema+', pg_catalog')
                with postgres_transaction(c) as store:
                    profile=store.one('profile_full',client['id'])
                    end=datetime.fromisoformat(profile['ends'])
                    aid=profile['appointment_id']
                    complete_intake(store,client['id'],owner,True,now=end)
                    ob.save_profile(store,client['id'],owner,'approve',values,prefs,True,now=end)
                try:
                    with postgres_transaction(c) as store:
                        ob.confirm_profile(store,client['id'],client,'1',str(aid),True,end.date(),now=end)
                        raise RuntimeError('profile rollback')
                except RuntimeError as exc:
                    if str(exc)!='profile rollback':raise
            assert control.execute('SELECT count(*) AS n FROM companion_goals WHERE user_id=%s',(client['id'],)).fetchone()['n']==0
            assert control.execute('SELECT confirmed FROM companion_intakes WHERE user_id=%s',(client['id'],)).fetchone()['confirmed'] is None
            barrier=Barrier(2)
            def confirm(_):
                with connect() as c:
                    c.execute('SET search_path TO '+schema+', pg_catalog')
                    barrier.wait(timeout=5)
                    with postgres_transaction(c) as store:return ob.confirm_profile(store,client['id'],client,'1',str(aid),True,end.date(),now=end)
            with ThreadPoolExecutor(2) as pool:ids=list(pool.map(confirm,(0,1)))
            assert ids[0]==ids[1]
            assert control.execute('SELECT count(*) AS n FROM companion_goals WHERE user_id=%s',(client['id'],)).fetchone()['n']==1
            assert control.execute('SELECT count(*) AS n FROM companion_steps WHERE goal_id=%s',(ids[0],)).fetchone()['n']==6
            print('PostgreSQL profile confirmation rollback and replay rehearsal passed.')
            # Rehearse the actual simulator membership service on a separate client.
            from postgres_demo_membership import rehearse_demo_membership
            rehearse_demo_membership(control,connect,schema,owner,start+timedelta(days=120),values,prefs)
            # Exercise the actual shared membership service, not a duplicate SQL implementation.
            import stripe_membership as sm
            import companion as cp
            member=dict(client,region='NY')
            paid_now=int(end.timestamp())+1
            control.execute('INSERT INTO companion_consents VALUES(%s,%s,%s)',(client['id'],cp.VERSION,paid_now))
            barrier=Barrier(2)
            def membership_reserve(i):
                with connect() as c:
                    c.execute('SET search_path TO '+schema+', pg_catalog')
                    barrier.wait(timeout=5)
                    try:
                        with postgres_transaction(c) as store:
                            sm.reserve_checkout(store,member,f'membership-{i}',True,str(sm.PRICE),now=paid_now)
                        return 200
                    except HTTPException as exc:return exc.status_code
            with ThreadPoolExecutor(2) as pool:assert sorted(pool.map(membership_reserve,(0,1)))==[200,409]
            mid=control.execute('SELECT id FROM stripe_membership_orders WHERE user_id=%s',(client['id'],)).fetchone()['id']
            with connect() as c:
                c.execute('SET search_path TO '+schema+', pg_catalog')
                with postgres_transaction(c) as store:
                    _,old=sm.claim_reconciliation(store,mid)
                    _,gen=sm.claim_reconciliation(store,mid)
                    assert sm.apply_reconciliation(store,mid,old,'active','sub_fixture','cus_fixture',paid_now+3600,1,None,paid_now)=='superseded'
                invoice=('in_membership_fixture',paid_now,paid_now+3600,1)
                try:
                    with postgres_transaction(c) as store:
                        sm.apply_reconciliation(store,mid,gen,'active','sub_fixture','cus_fixture',paid_now+3600,1,invoice,paid_now)
                        raise RuntimeError('membership rollback')
                except RuntimeError as exc:
                    if str(exc)!='membership rollback':raise
                assert not control.execute('SELECT 1 FROM stripe_membership_invoices WHERE order_id=%s',(mid,)).fetchone()
                with postgres_transaction(c) as store:
                    assert sm.apply_reconciliation(store,mid,gen,'active','sub_fixture','cus_fixture',paid_now+3600,1,invoice,paid_now)=='active'
                    assert sm.entitlement_shared(store,client['id'],paid_now)
                    _,pending=sm.claim_reconciliation(store,mid)
                    sm.request_cancel(store,mid,member)
                    assert sm.apply_reconciliation(store,mid,pending,'active','sub_fixture','cus_fixture',paid_now+3600,1,invoice,paid_now)=='superseded'
                    _,fresh=sm.claim_reconciliation(store,mid)
                    assert sm.apply_reconciliation(store,mid,fresh,'active','sub_fixture','cus_fixture',paid_now+3600,1,invoice,paid_now)=='active'
                    assert sm.entitlement_shared(store,client['id'],paid_now)['renew']==0
            print('PostgreSQL membership reservation, invoice rollback, entitlement and cancellation fencing rehearsal passed.')
            # Capture the paid, canceled-at-period-end membership before withdrawal.
            membership_before=control.execute('SELECT * FROM stripe_membership_orders WHERE id=%s',(mid,)).fetchone()
            invoice_before=control.execute('SELECT * FROM stripe_membership_invoices WHERE order_id=%s',(mid,)).fetchone()
            assert membership_before['revoked']==0 and membership_before['period_end']>paid_now
            assert invoice_before['valid']==1
            # Seed attributed feedback on the actual approved synthetic goal.
            feedback_goal=control.execute('SELECT id FROM companion_goals WHERE user_id=%s',(client['id'],)).fetchone()['id']
            feedback_day='2030-01-03'
            control.execute("INSERT INTO companion_checkins(user_id,day,available,worked,status,blocker) VALUES(%s,%s,15,0,'planned','time')",(client['id'],feedback_day))
            control.execute("INSERT INTO companion_coaching_feedback(user_id,day,goal_id,blocker,rating,token,tactic) VALUES(%s,%s,%s,'time','helpful','synthetic','primary_v1')",(client['id'],feedback_day,feedback_goal))
            feedback_before=control.execute('SELECT * FROM companion_coaching_feedback WHERE user_id=%s',(client['id'],)).fetchone()
            assert feedback_before['tactic']=='primary_v1'
            # Revocation and a verified intake payment must share the writer lock.
            privacy_client=control.execute("INSERT INTO users(email,name,password,role) VALUES('privacy@example.test','Fixture','not-a-login','client') RETURNING id,role").fetchone()
            privacy_start=start+timedelta(days=60)
            privacy_slot=control.execute("INSERT INTO slots(starts,ends,kind) VALUES(%s,%s,'discovery') RETURNING id",(privacy_start.isoformat(),(privacy_start+timedelta(minutes=30)).isoformat())).fetchone()['id']
            with connect() as c:
                c.execute('SET search_path TO '+schema+', pg_catalog')
                with postgres_transaction(c) as store:
                    reserve_intake(store,privacy_client['id'],privacy_slot,9900,'privacy-fixture')
                try:
                    with postgres_transaction(c) as store:
                        revoke_companion(store,client['id'],client,'withdraw')
                        raise RuntimeError('privacy rollback')
                except RuntimeError as exc:
                    if str(exc)!='privacy rollback':raise
                assert control.execute('SELECT count(*) AS n FROM companion_goals WHERE user_id=%s',(client['id'],)).fetchone()['n']==1
                assert control.execute('SELECT * FROM companion_coaching_feedback WHERE user_id=%s',(client['id'],)).fetchone()==feedback_before
                assert control.execute('SELECT * FROM stripe_membership_orders WHERE id=%s',(mid,)).fetchone()==membership_before
                assert control.execute('SELECT * FROM stripe_membership_invoices WHERE order_id=%s',(mid,)).fetchone()==invoice_before
                with postgres_transaction(c) as store:
                    assert sm.entitlement_shared(store,client['id'],paid_now)
            barrier=Barrier(2)
            def privacy_race(action):
                with connect() as c:
                    c.execute('SET search_path TO '+schema+', pg_catalog')
                    barrier.wait(timeout=5)
                    with postgres_transaction(c) as store:
                        if action=='withdraw':revoke_companion(store,privacy_client['id'],privacy_client,'withdraw')
                        else:finalize_paid_intake(store,'privacy-fixture','pi_privacy',ob.VERSION)
            with ThreadPoolExecutor(2) as pool:list(pool.map(privacy_race,('withdraw','paid')))
            assert control.execute("SELECT status FROM stripe_intake_orders WHERE id='privacy-fixture'").fetchone()['status']=='refund_due'
            assert not control.execute('SELECT 1 FROM companion_intakes WHERE user_id=%s',(privacy_client['id'],)).fetchone()
            assert not control.execute("SELECT 1 FROM appointments WHERE user_id=%s AND status='booked'",(privacy_client['id'],)).fetchone()
            # Claim a snapshot before either worker acquires the transaction lock.
            # Both commit orders must end with revoked access and retained billing evidence.
            with connect() as c:
                c.execute('SET search_path TO '+schema+', pg_catalog')
                with postgres_transaction(c) as store:
                    _,pending_generation=sm.claim_reconciliation(store,mid)
                    assert sm.entitlement_shared(store,client['id'],paid_now) is None
            barrier=Barrier(2)
            def membership_privacy_race(action):
                with connect() as c:
                    c.execute('SET search_path TO '+schema+', pg_catalog')
                    barrier.wait(timeout=5)
                    with postgres_transaction(c) as store:
                        if action=='withdraw':
                            revoke_companion(store,client['id'],client,'withdraw')
                            return 'withdrawn'
                        return sm.apply_reconciliation(store,mid,pending_generation,'active','sub_fixture','cus_fixture',paid_now+3600,1,invoice,paid_now)
            with ThreadPoolExecutor(2) as pool:
                withdrawn,reconciled=list(pool.map(membership_privacy_race,('withdraw','paid')))
            assert withdrawn=='withdrawn' and reconciled in ('active','superseded')
            assert control.execute('SELECT count(*) AS n FROM companion_goals WHERE user_id=%s',(client['id'],)).fetchone()['n']==0
            assert not control.execute('SELECT 1 FROM companion_coaching_feedback WHERE user_id=%s',(client['id'],)).fetchone()
            assert not control.execute('SELECT 1 FROM companion_consents WHERE user_id=%s',(client['id'],)).fetchone()
            assert not control.execute('SELECT 1 FROM companion_intakes WHERE user_id=%s',(client['id'],)).fetchone()
            def assert_revoked(store):
                row=store.one('membership_order',mid)
                assert (row['revoked'],row['cancel_requested'],row['period_end'],row['renew'])==(1,1,0,0)
                assert sm.entitlement_shared(store,client['id'],paid_now) is None
            with connect() as c:
                c.execute('SET search_path TO '+schema+', pg_catalog')
                with postgres_transaction(c) as store:
                    assert_revoked(store)
                    # Replay the pre-withdrawal generation after both workers finish.
                    assert sm.apply_reconciliation(store,mid,pending_generation,'active','sub_fixture','cus_fixture',paid_now+3600,1,invoice,paid_now)=='superseded'
                    # Even a newly claimed, provider-confirmed paid snapshot cannot
                    # restore entitlement after consent withdrawal.
                    _,post_withdrawal=sm.claim_reconciliation(store,mid)
                    assert sm.apply_reconciliation(store,mid,post_withdrawal,'active','sub_fixture','cus_fixture',paid_now+3600,1,invoice,paid_now)=='active'
                    assert_revoked(store)
            retained=control.execute('SELECT * FROM stripe_membership_invoices WHERE order_id=%s',(mid,)).fetchall()
            assert retained==[invoice_before]
            print('PostgreSQL consent withdrawal rollback, intake payment race and membership reconciliation race rehearsal passed.')
            from postgres_export_rehearsal import rehearse_export
            rehearse_export(control, connect, schema)
            from postgres_connector_rehearsal import rehearse_connector
            rehearse_connector(control, connect, schema)
            from postgres_development_rehearsal import rehearse_development
            rehearse_development(control, connect, schema)
        finally:
            control.execute('SET search_path TO pg_catalog')
            control.execute('DROP SCHEMA '+schema+' CASCADE')
    return 0

if __name__=='__main__':raise SystemExit(main())
