"""Shared MFA enrollment and account revocation, with real local app transactions."""
import hashlib
import pytest
from fastapi import HTTPException
import app as a
import account_security as security
import mfa_store as mfa
import session_store as sessions
from booking_store import BookingStore
from test_workflows import env


def fixture(c):
    uid=c.execute("SELECT id FROM users WHERE email='client@example.test'").fetchone()['id']
    store=BookingStore(c,'sqlite')
    return uid,store,sessions.issue(store,uid,now=3000),sessions.issue(store,uid,now=3000)


def test_enable_revoke_disable(env):
    with a.db(True) as c:
        uid,store,token,other=fixture(c)
        security.start(store,uid,token,3000)
        row=store.one('mfa_read',uid)
        assert not row['active']
        assert security.enable(store,uid,token,'invalid',3000) is None
        codes=security.enable(store,uid,token,mfa.otp(row['secret'],100),3000)
        assert len(codes)==len(set(codes))==8
        assert store.one('mfa_read',uid)['active']==1
        assert {r[0] for r in c.execute('SELECT digest FROM mfa_recovery WHERE user_id=?',(uid,))}=={hashlib.sha256(x.encode()).hexdigest() for x in codes}
        assert sessions.identity(store,token,now=3001)
        assert sessions.identity(store,other,now=3001) is None
        with pytest.raises(HTTPException) as exc:
            security.start(store,uid,token,3001)
        assert exc.value.status_code==409
        assert not security.revoke(store,uid,token,'invalid','revoke',3001)
        assert security.revoke(store,uid,token,codes[0],'revoke',3001)
        assert sessions.identity(store,token,now=3001) is None
        assert store.one('mfa_read',uid)['active']==1
        fresh=sessions.issue(store,uid,now=3002)
        assert security.revoke(store,uid,fresh,codes[1],'disable',3002)
        assert store.one('mfa_read',uid) is None
        assert c.execute('SELECT count(*) FROM mfa_recovery WHERE user_id=?',(uid,)).fetchone()[0]==0
        assert sessions.identity(store,fresh,now=3002) is None


def test_expired_and_wrong_session(env):
    with a.db(True) as c:
        uid,store,token,other=fixture(c)
        security.start(store,uid,token,3000)
        row=store.one('mfa_read',uid)
        assert security.enable(store,uid,token,mfa.otp(row['secret'],121),3630) is None
        assert not store.one('mfa_read',uid)['active']
        sessions.revoke(store,other)
        with pytest.raises(HTTPException) as exc:
            security.start(store,uid,other,3001)
        assert exc.value.status_code==401


def test_enable_rollback(env):
    with a.db(True) as c:
        uid,store,token,other=fixture(c)
        security.start(store,uid,token,3000)
        code=mfa.otp(store.one('mfa_read',uid)['secret'],100)
    with pytest.raises(RuntimeError):
        with a.db(True) as c:
            store=BookingStore(c,'sqlite')
            assert security.enable(store,uid,token,code,3000)
            raise RuntimeError('rollback')
    with a.db(True) as c:
        store=BookingStore(c,'sqlite')
        assert store.one('mfa_read',uid)['active']==0
        assert store.one('mfa_read',uid)['last_step']==-1
        assert sessions.identity(store,other,now=3000)
        assert not c.execute('SELECT 1 FROM mfa_recovery WHERE user_id=?',(uid,)).fetchone()
        assert not c.execute("SELECT 1 FROM audit WHERE actor=? AND action='mfa_enabled'",(uid,)).fetchone()
        assert security.enable(store,uid,token,code,3000)
