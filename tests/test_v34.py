"""Shared questionnaire and goal creation transaction tests."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
import pytest
from fastapi import HTTPException
import app as a
import onboarding as ob
from booking_store import BookingStore, book_demo_intake, complete_intake
from test_workflows import env

VALUES=dict(domain='routine',days=14,minutes=30,blocker='schedule',style='structured',cadence='weekly')
PREFS=dict(tone='warm',detail='brief',format='example',accountability='gentle')


def setup(c):
    owner=dict(a.one(c,"SELECT * FROM users WHERE role='owner'"))
    client=dict(a.one(c,"SELECT * FROM users WHERE email='client@example.test'"))
    start=datetime.now(timezone.utc)+timedelta(days=100);end=start+timedelta(minutes=30)
    slot=c.execute("INSERT INTO slots(starts,ends,kind) VALUES(?,?,'discovery')",(start.isoformat(),end.isoformat())).lastrowid
    store=BookingStore(c,'sqlite');aid=book_demo_intake(store,client['id'],slot,0,ob.VERSION)
    with pytest.raises(HTTPException) as exc:ob.save_profile(store,client['id'],client,'draft',VALUES,PREFS,False,now=start)
    assert exc.value.status_code==403
    with pytest.raises(HTTPException) as exc:ob.save_profile(store,client['id'],owner,'approve',VALUES,PREFS,True,now=start)
    assert exc.value.status_code==409
    ob.save_profile(store,client['id'],owner,'draft',VALUES,PREFS,False,now=start)
    complete_intake(store,client['id'],owner,True,now=end)
    ob.save_profile(store,client['id'],owner,'approve',VALUES,PREFS,True,now=end)
    return owner,client,aid,end


def test_confirm_race(env):
    with a.db(True) as c:owner,client,aid,end=setup(c)
    barrier=Barrier(2)
    def confirm(_):
        barrier.wait(timeout=5)
        with a.db(True) as c:return ob.confirm_profile(BookingStore(c,'sqlite'),client['id'],client,'2',str(aid),True,end.date(),now=end)
    with ThreadPoolExecutor(2) as pool:ids=list(pool.map(confirm,(0,1)))
    assert ids[0]==ids[1]
    with a.db(True) as c:
        assert a.scalar(c,'SELECT COUNT(*) FROM companion_goals')==1
        assert a.scalar(c,'SELECT COUNT(*) FROM companion_steps')==6
        assert a.one(c,'SELECT blocker FROM companion_goals')['blocker']=='schedule'
        with pytest.raises(HTTPException) as exc:ob.save_profile(BookingStore(c,'sqlite'),client['id'],owner,'approve',VALUES,PREFS,True,now=end)
        assert exc.value.status_code==409


def test_approval_revision_and_rollback(env):
    with a.db(True) as c:
        owner,client,aid,end=setup(c)
        store=BookingStore(c,'sqlite')
        ob.save_profile(store,client['id'],owner,'approve',VALUES|{'blocker':'time'},PREFS,True,now=end)
        with pytest.raises(HTTPException) as exc:ob.confirm_profile(store,client['id'],client,'2',str(aid),True,end.date(),now=end)
        assert exc.value.status_code==409
        with pytest.raises(HTTPException) as exc:ob.confirm_profile(store,client['id'],owner,'3',str(aid),True,end.date(),now=end)
        assert exc.value.status_code==403
    with pytest.raises(RuntimeError,match='rollback'):
        with a.db(True) as c:
            ob.confirm_profile(BookingStore(c,'sqlite'),client['id'],client,'3',str(aid),True,end.date(),now=end)
            raise RuntimeError('rollback')
    with a.db(True) as c:
        assert a.scalar(c,'SELECT COUNT(*) FROM companion_goals')==0
        assert a.scalar(c,'SELECT COUNT(*) FROM companion_steps')==0
        assert ob.profile(c,client['id'])['confirmed'] is None
        gid=ob.confirm_profile(BookingStore(c,'sqlite'),client['id'],client,'3',str(aid),True,end.date(),now=end)
        assert a.one(c,'SELECT blocker FROM companion_goals WHERE id=?',gid)['blocker']=='time'
