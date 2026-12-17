"""Same connector access contract on SQLite and disposable PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
import hashlib
from fastapi import HTTPException

from booking_store import postgres_transaction, revoke_companion
import connector_store as cs
from client_connector import tool_call_shared
import companion, onboarding, planner

NOW=1900000000
DAY=date(2030,1,20)


def fixture_query(store, sql, *params):
    # Only fixture-owned fixed statements, never caller-supplied application SQL.
    if store.dialect!='sqlite':
        sql=sql.replace('?','%s')
    return store.connection.execute(sql,params)


def seed_connector(store,prefix='connector',appointment_year=2029):
    q=lambda sql,*args:fixture_query(store,sql,*args)
    users=[q("INSERT INTO users(email,name,password,role) VALUES(?,'Connector fixture','not-a-login','client') RETURNING id",
             f'{prefix}-fixture-{i}@example.test').fetchone()['id'] for i in (1,2)]
    first,second=users
    goals=[planner.make_plan_shared(store,uid,'career',30,15,DAY) for uid in users]
    appointments=[]
    for i,uid in enumerate(users):
        slot=q("INSERT INTO slots(starts,ends,kind) VALUES(?,?,'discovery') RETURNING id",
               f'{appointment_year}-01-2{i}T10:00:00+00:00',f'{appointment_year}-01-2{i}T11:00:00+00:00').fetchone()['id']
        aid=q("INSERT INTO appointments(user_id,slot_id,status) VALUES(?,?,'completed') RETURNING id",uid,slot).fetchone()['id']
        appointments.append(aid)
        q('INSERT INTO companion_intakes(user_id,appointment_id,version,approved,confirmed,revision,goal_id) VALUES(?,?,?,?,?,1,?)',
          uid,aid,onboarding.VERSION,NOW-1,NOW-1,goals[i])
        q('INSERT INTO companion_consents(user_id,version,accepted) VALUES(?,?,?)',uid,companion.VERSION,NOW-1)
        q('INSERT INTO companion_memberships(user_id,price,period_end,renew,cycle) VALUES(?,2900,?,1,1)',uid,NOW+7200)
    return first,second,goals,appointments


def denied(fn,status):
    try:
        fn()
    except HTTPException as exc:
        assert exc.status_code==status,(exc.status_code,exc.detail)
    else:
        raise AssertionError('Connector request unexpectedly permitted.')


def exercise_connector(store, fixture):
    first,second,(own,foreign),(aid,other_aid)=fixture
    q=lambda sql,*args:fixture_query(store,sql,*args)
    denied(lambda:cs.issue_shared(store,first,'unknown',NOW),400)
    first_raw=cs.issue_shared(store,first,'claude',NOW)
    raw=cs.issue_shared(store,first,'claude',NOW)
    other_platform=cs.issue_shared(store,first,'chatgpt',NOW)
    assert raw!=first_raw and raw!=other_platform
    denied(lambda:cs.principal_shared(store,first_raw,NOW),401)
    denied(lambda:cs.principal_shared(store,raw,NOW+cs.TTL),401)
    assert cs.principal_shared(store,raw,NOW)==first
    assert cs.principal_shared(store,other_platform,NOW)==first
    digest=q("SELECT digest FROM companion_connector_tokens WHERE user_id=? AND platform='claude'",first).fetchone()['digest']
    assert digest==hashlib.sha256(raw.encode()).hexdigest() and raw not in str(cs.links(store,first,NOW))
    assert cs.links(store,second,NOW)==[]
    assert [g['id'] for g in tool_call_shared(store,first,'get_my_plan',{},DAY)['goals']]==[own]
    assert tool_call_shared(store,first,'compare_my_priorities',{'minutes':0},DAY)['options'][0]['id']==own
    assert tool_call_shared(store,first,'get_my_next_step',{'goal_id':own},DAY)['guidance']
    try:
        tool_call_shared(store,first,'get_my_next_step',{'goal_id':foreign},DAY)
    except ValueError:
        pass
    else:
        raise AssertionError('Foreign goal exposed.')
    # A malformed legacy profile cannot confer access even if paid and confirmed.
    q('UPDATE companion_intakes SET goal_id=? WHERE user_id=?',foreign,first)
    denied(lambda:cs.principal_shared(store,raw,NOW),403)
    q('UPDATE companion_intakes SET goal_id=? WHERE user_id=?',own,first)
    q('DELETE FROM companion_intakes WHERE user_id=?',second)
    q('UPDATE companion_intakes SET appointment_id=? WHERE user_id=?',other_aid,first)
    denied(lambda:cs.principal_shared(store,raw,NOW),403)
    q('UPDATE companion_intakes SET appointment_id=? WHERE user_id=?',aid,first)
    q('UPDATE companion_intakes SET revision=2 WHERE user_id=?',first)
    denied(lambda:cs.principal_shared(store,raw,NOW),403)
    raw=cs.issue_shared(store,first,'claude',NOW)
    assert cs.principal_shared(store,raw,NOW)==first
    # An existing Stripe order denies simulation fallback even with disabled or
    # invalid provider configuration. Positive entitlement needs verified evidence.
    q("INSERT INTO stripe_membership_orders(id,user_id,amount,created,expires,appointment_id,revision,status,period_end,verified,renew) VALUES('connector-order',?,2900,?,?,?,?, 'active',?,?,1)",
      first,NOW-60,NOW+3600,aid,2,NOW+3600,NOW)
    denied(lambda:cs.principal_shared(store,raw,NOW),403)
    denied(lambda:cs.principal_shared(store,raw,NOW,True,False),403)
    denied(lambda:cs.principal_shared(store,raw,NOW,True,True),403)
    q("INSERT INTO stripe_membership_invoices(id,order_id,amount,period_start,period_end,verified,valid) VALUES('connector-invoice','connector-order',2900,?,?,?,1)",
      NOW-60,NOW+3600,NOW)
    assert cs.principal_shared(store,raw,NOW,True,True)==first
    denied(lambda:cs.principal_shared(store,raw,NOW+600,True,True),403)
    q("DELETE FROM stripe_membership_invoices WHERE order_id='connector-order'")
    q("DELETE FROM stripe_membership_orders WHERE id='connector-order'")
    q("INSERT INTO settings(key,value) VALUES('restored_offline','1') ON CONFLICT(key) DO UPDATE SET value=excluded.value")
    denied(lambda:cs.principal_shared(store,raw,NOW),403)
    q("DELETE FROM settings WHERE key='restored_offline'")
    q("INSERT INTO settings(key,value) VALUES('companion_chat_control','paused:fixture-pause') ON CONFLICT(key) DO UPDATE SET value=excluded.value")
    denied(lambda:cs.principal_shared(store,raw,NOW),403)
    q("UPDATE settings SET value='running:fixture-resume' WHERE key='companion_chat_control'")
    denied(lambda:cs.principal_shared(store,raw,NOW),403)
    raw=cs.issue_shared(store,first,'claude',NOW)
    other_platform=cs.issue_shared(store,first,'chatgpt',NOW)
    cs.revoke_platform(store,first,'claude')
    denied(lambda:cs.principal_shared(store,raw,NOW),401)
    assert cs.principal_shared(store,other_platform,NOW)==first
    return other_platform


def rehearse_connector(control,connect,schema):
    if schema!='coaching_booking_rehearsal':
        raise ValueError('Unexpected rehearsal schema.')
    with postgres_transaction(control) as store:
        fixture=seed_connector(store)
        other=exercise_connector(store,fixture)
    uid=fixture[0]
    gate=Barrier(2)
    def rotate(_):
        with connect() as c:
            c.execute('SET search_path TO coaching_booking_rehearsal, pg_catalog')
            gate.wait(timeout=5)
            with postgres_transaction(c) as store:
                return cs.issue_shared(store,uid,'claude',NOW)
    with ThreadPoolExecutor(2) as pool:
        tokens=list(pool.map(rotate,range(2)))
    with postgres_transaction(control) as store:
        valid=[]
        for raw in tokens:
            try:valid.append(cs.principal_shared(store,raw,NOW))
            except HTTPException as exc:assert exc.status_code==401
        assert valid==[uid]
    gate=Barrier(2)
    def withdrawal_race(action):
        with connect() as c:
            c.execute('SET search_path TO coaching_booking_rehearsal, pg_catalog')
            gate.wait(timeout=5)
            with postgres_transaction(c) as store:
                if action=='withdraw':
                    revoke_companion(store,uid,{'id':uid,'role':'client'},'withdraw')
                    return None
                try:return cs.issue_shared(store,uid,'claude',NOW)
                except HTTPException as exc:assert exc.status_code==403
    with ThreadPoolExecutor(2) as pool:
        _,raced=list(pool.map(withdrawal_race,('withdraw','issue')))
    with postgres_transaction(control) as store:
        assert cs.links(store,uid,NOW)==[]
        for token in [other,*tokens]+([raced] if raced else []):
            denied(lambda:cs.principal_shared(store,token,NOW),401)
        denied(lambda:cs.issue_shared(store,uid,'claude',NOW),403)
    print('PostgreSQL MCP token binding, entitlement, read tools, legacy rejection, rotation and withdrawal race rehearsal passed.')
