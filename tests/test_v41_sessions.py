"""Shared session lifecycle and HTTP replay regression tests."""
import hashlib
import secrets

import pytest
from fastapi.testclient import TestClient

import app as a
from booking_store import BookingStore
import session_store as sessions
from test_workflows import env, login, post


def test_session_lifecycle(env):
    with a.db(True) as c:
        store = BookingStore(c, 'sqlite')
        uid = c.execute("SELECT id FROM users WHERE email='client@example.test'").fetchone()['id']
        first = sessions.issue(store, uid, now=100)
        second = sessions.issue(store, uid, now=100)
        rotated = sessions.issue(store, uid, previous=first, now=101)
        assert sessions.identity(store, first, now=102) is None
        assert sessions.identity(store, second, now=102)['id'] == uid
        row = sessions.identity(store, rotated, now=102)
        assert row['id'] == uid and row['csrf']
        assert sessions.identity(store, rotated, now=101 + sessions.TTL) is None
        assert sessions.identity(store, 'x' * 10000, now=102) is None
        assert sessions.identity(store, 'é' * 43, now=102) is None
        keys = {r['token'] for r in c.execute('SELECT token FROM sessions')}
        assert keys == {hashlib.sha256(t.encode()).hexdigest() for t in (second, rotated)}
        sessions.revoke_user(store, uid)
        assert sessions.identity(store, second, now=102) is None
        assert sessions.identity(store, rotated, now=102) is None


def test_failed_rotation_rolls_back(env, monkeypatch):
    with a.db(True) as c:
        store = BookingStore(c, 'sqlite')
        uid = c.execute("SELECT id FROM users WHERE email='client@example.test'").fetchone()['id']
        original = sessions.issue(store, uid, now=100)
        collision = sessions.issue(store, uid, now=100)
    monkeypatch.setattr(secrets, 'token_urlsafe', lambda n: collision if n == 32 else 'csrf-fixture')
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError):
        with a.db(True) as c:
            sessions.issue(BookingStore(c, 'sqlite'), uid, previous=original, now=101)
    with a.db() as c:
        store = BookingStore(c, 'sqlite')
        assert sessions.identity(store, original, now=102)
        assert sessions.identity(store, collision, now=102)


def test_http_login_rotates_and_logout_revokes(env):
    client = login('client@example.test', env)
    old = client.cookies.get('session')
    other = login('client@example.test', env)
    # A fresh successful login with the existing browser cookie rotates it.
    response = post(client, 'login', '/login', email='client@example.test',
                    password=env['client@example.test'])
    assert response.status_code == 303
    new = client.cookies.get('session')
    assert new != old
    replay = TestClient(a.app)
    assert replay.get('/portal', headers={'Cookie': 'session=' + old}).status_code == 401
    assert other.get('/portal').status_code == 200
    assert client.get('/portal').status_code == 200
    assert post(client, 'logout', '/portal').status_code == 303
    assert replay.get('/portal', headers={'Cookie': 'session=' + new}).status_code == 401
    assert other.get('/portal').status_code == 200
