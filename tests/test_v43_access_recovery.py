"""Access-code rotation, atomic reset and bounded failed redemption."""
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
import app as a
import access_recovery as access
import session_store as sessions
from booking_store import BookingStore
from test_workflows import env, token, login, post

NEW='synthetic-password-42'


def fixture(c):
    return BookingStore(c,'sqlite'),c.execute("SELECT id FROM users WHERE email='client@example.test'").fetchone()['id']


def test_single_use_and_expiry(env):
    with a.db(True) as c:
        store,uid=fixture(c)
        old=access.issue(store,uid,100)
        code=access.issue(store,uid,101)
        active=sessions.issue(store,uid,now=102)
        assert not access.redeem(store,old,NEW,a.password,102)
        assert not access.redeem(store,code,NEW,a.password,101+access.TTL)
        assert access.redeem(store,code,NEW,a.password,102)
        assert not access.redeem(store,code,NEW,a.password,102)
        assert sessions.identity(store,active,now=102) is None
        assert a.verify(NEW,c.execute('SELECT password FROM users WHERE id=?',(uid,)).fetchone()[0])
        assert c.execute('SELECT count(*) FROM access_tokens WHERE used=0 AND user_id=?',(uid,)).fetchone()[0]==0


def test_reset_rollback(env):
    with a.db(True) as c:
        store,uid=fixture(c)
        code=access.issue(store,uid,100)
        active=sessions.issue(store,uid,now=100)
    def fail(_):
        raise RuntimeError('hash failure')
    with pytest.raises(RuntimeError,match='hash failure'):
        with a.db(True) as c:
            access.redeem(BookingStore(c,'sqlite'),code,NEW,fail,101)
    with a.db(True) as c:
        store,_=fixture(c)
        assert sessions.identity(store,active,now=101)
        assert access.redeem(store,code,NEW,a.password,101)


def test_password_change_invalidates_pending_code(env):
    client=login('client@example.test',env)
    with a.db(True) as c:
        store,uid=fixture(c)
        import time
        code=access.issue(store,uid,int(time.time()))
    assert post(client,'password','/portal',current=env['client@example.test'],new=NEW).status_code==303
    public=TestClient(a.app)
    response=public.post('/business/redeem',data={'csrf':token(public,'/access'),'code':code,'password':'another-password'},follow_redirects=False)
    assert response.status_code==400


def test_failed_attempts_commit(env,monkeypatch):
    # Pin only the business route clock; do not change the application session clock.
    import business
    from types import SimpleNamespace
    monkeypatch.setattr(business,'time',SimpleNamespace(time=lambda: 3000))
    client=TestClient(a.app)
    for _ in range(access.LIMIT):
        response=client.post('/business/redeem',data={'csrf':token(client,'/access'),'code':'bad','password':NEW},follow_redirects=False)
        assert response.status_code==400
    assert client.post('/business/redeem',data={'csrf':token(client,'/access'),'code':'bad','password':NEW},follow_redirects=False).status_code==429


def test_owner_code_refused(env):
    with a.db(True) as c:
        store=BookingStore(c,'sqlite')
        uid=c.execute("SELECT id FROM users WHERE role='owner'").fetchone()['id']
        with pytest.raises(HTTPException) as exc:
            access.issue(store,uid,100)
        assert exc.value.status_code==403
