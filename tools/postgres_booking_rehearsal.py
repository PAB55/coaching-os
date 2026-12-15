"""Run actual shared booking code against a disposable PostgreSQL CI database.
Never point this program at an existing owner or production database.
"""
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from pathlib import Path
from threading import Barrier

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from booking_store import book, postgres_transaction
from fastapi import HTTPException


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
            print('PostgreSQL shared booking concurrency, atomic rollback and payment hold rehearsal passed.')
        finally:
            control.execute('SET search_path TO pg_catalog')
            control.execute('DROP SCHEMA '+schema+' CASCADE')
    return 0

if __name__=='__main__':raise SystemExit(main())
