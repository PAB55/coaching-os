"""Shared synthetic personal export fixture and actual PostgreSQL snapshot check."""
import json
from datetime import date
from booking_store import BookingStore, postgres_transaction
from database_runtime import postgres_rehearsal_snapshot
from privacy_export import personal_export_shared
import planner

NOW = 1900000000
DAY = date(2030, 1, 20)
SECRETS = ('fixture-private-password', 'fixture-private-nonce',
           'fixture-private-mfa', 'fixture-private-token', 'fixture-private-csrf',
           'fixture-private-reply')


def seed_export(store):
    """Insert deliberately inconsistent legacy references, not real records.

    Only fixed synthetic fixture SQL is converted; never application/query input.
    """
    def q(sql, *params):
        if store.dialect != 'sqlite':
            sql = sql.replace('?', '%s')
        return store.connection.execute(sql, params)

    users = [q("INSERT INTO users(email,name,password,role) VALUES(?,?,?,'client') RETURNING id",
               f'export-rehearsal-{i}@example.test', f'Export fixture {i}', SECRETS[0]).fetchone()['id']
             for i in (1, 2)]
    first, second = users
    own, foreign, expired = [planner.make_plan_shared(store, uid, 'career', 30, 15, DAY)
                             for uid in (first, second, first)]
    for gid, updated in ((own, NOW-7776000), (foreign, NOW), (expired, NOW-7776001)):
        q("INSERT INTO companion_bookmarks(user_id,goal_id,focus,updated) VALUES(?,?,'next',?)",
          first, gid, updated)
    q("INSERT INTO companion_memory(user_id,enabled,nonce,goal_id,intent,updated) VALUES(?,1,?,?,'next',?)",
      first, SECRETS[1], own, NOW-2592000)
    q("INSERT INTO companion_goal_reviews(goal_id,user_id,reviewed,revision,decision,completed,remaining_minutes) VALUES(?,?,?,1,'keep',0,10)",
      own, first, DAY.isoformat())
    q("INSERT INTO companion_goal_reviews(goal_id,user_id,reviewed,revision,decision,completed,remaining_minutes) VALUES(?,?,?,1,'keep',0,10)",
      foreign, first, DAY.isoformat())
    for gid in (own, foreign):
        q("INSERT INTO companion_step_events(user_id,goal_id,ordinal,done,day) VALUES(?,?,0,1,?)", first, gid, DAY.isoformat())
    q("INSERT INTO mfa(user_id,secret,active,created) VALUES(?,?,1,?)", first, SECRETS[2], NOW)
    q("INSERT INTO sessions(token,user_id,csrf,expires) VALUES(?,?,?,?)", SECRETS[3], first, SECRETS[4], NOW+60)
    q("INSERT INTO companion_turns(user_id,topic,reply,created) VALUES(?,'planning',?,?)", second, SECRETS[5], NOW)
    slot = q("INSERT INTO slots(starts,ends,kind) VALUES('2030-01-20T10:00:00+00:00','2030-01-20T11:00:00+00:00','discovery') RETURNING id").fetchone()['id']
    aid = q("INSERT INTO appointments(user_id,slot_id,status) VALUES(?,?,'completed') RETURNING id", second, slot).fetchone()['id']
    q("INSERT INTO companion_intake_payments(appointment_id,user_id,amount,created) VALUES(?,?,100,?)", aid, first, NOW)
    q("INSERT INTO companion_intakes(user_id,appointment_id,version,goal_id) VALUES(?,?,?,?)", first, aid, 'fixture', foreign)
    q("INSERT INTO stripe_intake_orders(id,user_id,slot_id,amount,created,expires,status,appointment_id) VALUES('export-order',?,?,100,?,?,'booked',?)",
      first, slot, NOW, NOW+1, aid)
    return first, second, own, foreign


def assert_export(store, fixture):
    first, second, own, foreign = fixture
    data = personal_export_shared(store, first, NOW)
    assert data['profile']['id']==first and set(data['profile'])=={'id','email','name','role','region','marketing','created'}
    assert data['companion_memory']==[{'enabled':1,'goal_id':own,'intent':'next','updated':NOW-2592000}]
    assert data['companion_bookmarks']==[{'goal_id':own,'focus':'next','updated':NOW-7776000}]
    assert [r['goal_id'] for r in data['companion_goal_reviews']]==[own]
    assert [r['goal_id'] for r in data['companion_step_events']]==[own]
    assert data['account_security']=={'mfa_enabled':True}
    assert not data['companion_intake_payments'] and not data['companion_intake']
    assert data['stripe_test_intake_orders'][0]['appointment_id'] is None
    assert data['stripe_test_intake_orders'][0]['amount']==100
    assert not data['companion_responses']
    assert all(secret not in json.dumps(data) for secret in SECRETS)
    assert foreign not in [g['id'] for g in data['companion_goals']]
    later = personal_export_shared(store, first, NOW+1)
    assert later['companion_memory']==[{'enabled':1,'goal_id':None,'intent':None,'updated':None}]
    assert not later['companion_bookmarks']
    other = personal_export_shared(store, second, NOW)
    assert [g['id'] for g in other['companion_goals']]==[foreign]
    assert not other['companion_memory'] and not other['companion_goal_reviews']
    assert not other['stripe_test_intake_orders'] and not other['account_security']['mfa_enabled']
    assert other['companion_responses'][0]['reply']==SECRETS[5]
    return data


def rehearse_export(control, connect, schema):
    if schema != 'coaching_booking_rehearsal':
        raise ValueError('Unexpected rehearsal schema.')
    with postgres_transaction(control) as store:
        fixture = seed_export(store)
    with postgres_rehearsal_snapshot(control) as c:
        store=BookingStore(c,'postgres-rehearsal')
        data=assert_export(store, fixture)
        first, _, _, foreign=fixture
        with connect() as writer:
            writer.execute('SET search_path TO coaching_booking_rehearsal, pg_catalog')
            with postgres_transaction(writer):
                writer.execute('UPDATE companion_memory SET goal_id=%s,updated=%s WHERE user_id=%s',(foreign,NOW,first))
                writer.execute("INSERT INTO tasks(user_id,title) VALUES(%s,'New post-snapshot task')",(first,))
        assert personal_export_shared(store,first,NOW)==data
    with postgres_rehearsal_snapshot(control) as c:
        current=personal_export_shared(BookingStore(c,'postgres-rehearsal'),first,NOW)
        assert current['companion_memory']==[{'enabled':1,'goal_id':None,'intent':None,'updated':None}]
        assert current['tasks'][0]['title']=='New post-snapshot task'
    import psycopg
    try:
        with postgres_rehearsal_snapshot(control) as c:
            c.execute('DELETE FROM companion_memory WHERE user_id=%s',(first,))
    except psycopg.errors.ReadOnlySqlTransaction:
        pass
    else:
        raise AssertionError('Read-only snapshot allowed write.')
    print('PostgreSQL complete personal export, legacy ownership exclusion, retention boundaries and read-only concurrent snapshot rehearsal passed.')
