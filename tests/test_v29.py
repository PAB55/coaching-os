"""SQLite exercises the same booking service used by the PostgreSQL rehearsal."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from threading import Barrier
import pytest
from fastapi import HTTPException
from test_workflows import env
import app as a
from booking_store import BookingStore, POSTGRES, SQLITE, book


def setup(c):
    u=a.one(c,"SELECT * FROM users WHERE email='client@example.test'")
    c.execute('INSERT INTO acceptances(user_id,version) VALUES(?,1)',(u['id'],))
    p=c.execute("INSERT INTO purchases(user_id,program_id,amount,credits,status,event_id) VALUES(?,1,100,1,'paid','fixture-v29')",(u['id'],)).lastrowid
    start=datetime.now(timezone.utc)+timedelta(days=60)
    slots=[]
    for offset in (0,30,120):
        s=start+timedelta(minutes=offset)
        slots.append(c.execute("INSERT INTO slots(starts,ends,kind) VALUES(?,?,'session')",(s.isoformat(),(s+timedelta(hours=1)).isoformat())).lastrowid)
    return dict(u),p,slots

@pytest.mark.parametrize('indices,expected', [((0,0),[200,409]),((0,1),[200,409]),((0,2),[200,403])])
def test_booking_race(env,indices,expected):
    with a.db(True) as c:u,p,slots=setup(c)
    barrier=Barrier(2)
    def attempt(index):
        barrier.wait(timeout=5)
        try:
            with a.db(True) as c:a.book(c,slots[index],u=u,purchase=p)
            return 200
        except HTTPException as e:return e.status_code
    with ThreadPoolExecutor(2) as pool:assert sorted(pool.map(attempt,indices))==sorted(expected)
    with a.db() as c:
        assert a.scalar(c,'SELECT COUNT(*) FROM appointments')==1
        assert a.scalar(c,"SELECT COUNT(*) FROM outbox WHERE kind='appointment'")==1
        assert a.balance(c,p)==0


def test_booking_rollback_and_hold(env):
    with a.db(True) as c:u,p,slots=setup(c)
    with pytest.raises(RuntimeError,match='rollback'):
        with a.db(True) as c:
            a.book(c,slots[0],u=u,purchase=p)
            raise RuntimeError('rollback')
    with a.db(True) as c:
        assert a.scalar(c,'SELECT COUNT(*) FROM appointments')==0
        assert a.scalar(c,"SELECT COUNT(*) FROM outbox WHERE kind='appointment'")==0
        assert a.balance(c,p)==1
        c.execute("INSERT INTO stripe_intake_orders(id,user_id,slot_id,amount,created,expires,status) VALUES('fixture-hold',?,?,100,1,2,'pending')",(u['id'],slots[1]))
    with pytest.raises(HTTPException) as exc:
        with a.db(True) as c:a.book(c,slots[0],u=u,purchase=p)
    assert exc.value.status_code==409
    with a.db(True) as c:
        c.execute("UPDATE stripe_intake_orders SET status='expired'")
        aid=a.book(c,slots[0],u=u,purchase=p)
        assert aid>0 and a.balance(c,p)==0


def test_dialect_catalog_is_explicit():
    assert set(SQLITE)==set(POSTGRES)
    assert POSTGRES['insert'].endswith('RETURNING id')
    assert all('?' not in sql for sql in POSTGRES.values())
    with pytest.raises(ValueError):BookingStore(None,'production')
    with pytest.raises(HTTPException) as e:book(None,1)
    assert e.value.status_code==400
