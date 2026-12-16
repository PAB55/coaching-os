"""Shared availability and attendance transaction regressions."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
import pytest
from fastapi import HTTPException
import app as a
import availability
from booking_store import BookingStore, book_demo_intake, complete_intake, transition
from test_workflows import env


def test_series_validated_before_writes(env):
    with a.db(True) as c:
        now=datetime(2030,1,1,tzinfo=timezone.utc)
        availability.add(c,'2030-02-08T09:00','session','1',a.TZ,now)
        sid=c.execute("SELECT id FROM slots WHERE starts='2030-02-08T14:00:00+00:00'").fetchone()['id']
        availability.remove(c,sid,now)
        with pytest.raises(availability.Conflict):
            availability.add(c,'2030-02-01T09:00','discovery','4',a.TZ,now)
        assert not c.execute("SELECT 1 FROM slots WHERE starts='2030-02-01T14:00:00+00:00'").fetchone()
        assert c.execute('SELECT closed FROM slots WHERE id=?',(sid,)).fetchone()['closed']==1


def test_withdraw_vs_intake_race(env):
    with a.db(True) as c:
        uid=a.scalar(c,"SELECT id FROM users WHERE email='client@example.test'")
        start=datetime.now(timezone.utc)+timedelta(days=100)
        sid=c.execute("INSERT INTO slots(starts,ends,kind) VALUES(?,?,'discovery')",(start.isoformat(),(start+timedelta(minutes=30)).isoformat())).lastrowid
    barrier=Barrier(2)
    def attempt(action):
        barrier.wait(timeout=5)
        try:
            with a.db(True) as c:
                store=BookingStore(c,'sqlite')
                if action=='withdraw':availability.remove_shared(store,sid,datetime.now(timezone.utc))
                else:book_demo_intake(store,uid,sid,0,'fixture')
            return 200
        except availability.Conflict:return 409
        except HTTPException as exc:return exc.status_code
    with ThreadPoolExecutor(2) as pool:assert sorted(pool.map(attempt,('withdraw','book')))==[200,409]
    with a.db() as c:
        closed=a.scalar(c,'SELECT closed FROM slots WHERE id=?',sid)
        booked=a.scalar(c,"SELECT count(*) FROM appointments WHERE slot_id=? AND status='booked'",sid)
        assert closed+booked==1


def test_attendance_vs_cancel_and_role_gate(env):
    with a.db(True) as c:
        owner=dict(a.one(c,"SELECT * FROM users WHERE role='owner'"))
        client=dict(a.one(c,"SELECT * FROM users WHERE email='client@example.test'"))
        start=datetime.now(timezone.utc)+timedelta(days=100)
        end=start+timedelta(minutes=30)
        sid=c.execute("INSERT INTO slots(starts,ends,kind) VALUES(?,?,'discovery')",(start.isoformat(),end.isoformat())).lastrowid
        store=BookingStore(c,'sqlite');aid=book_demo_intake(store,client['id'],sid,0,'fixture')
        with pytest.raises(HTTPException) as exc:complete_intake(store,client['id'],client,True,now=end)
        assert exc.value.status_code==403
        with pytest.raises(HTTPException) as exc:complete_intake(store,client['id'],owner,True,now=start)
        assert exc.value.status_code==409
    barrier=Barrier(2)
    def attempt(action):
        barrier.wait(timeout=5)
        try:
            with a.db(True) as c:
                store=BookingStore(c,'sqlite')
                if action=='complete':complete_intake(store,client['id'],owner,True,now=end)
                else:transition(store,aid,client,'cancel')
            return 200
        except HTTPException as exc:return exc.status_code
    with ThreadPoolExecutor(2) as pool:assert sorted(pool.map(attempt,('complete','cancel')))==[200,409]
    with a.db() as c:assert a.one(c,'SELECT status FROM appointments WHERE id=?',aid)['status'] in ('cancelled','completed')
