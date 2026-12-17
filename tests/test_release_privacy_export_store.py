"""Actual SQLite HTTP and store snapshot; same fixture SQL/assertions as PostgreSQL."""
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
import app as a
from booking_store import BookingStore
from database_runtime import sqlite_scope
from privacy_export import personal_export_shared
from tools.postgres_export_rehearsal import seed_export, assert_export, NOW
from test_workflows import env, login


def test_export_ownership_retention_and_allowlist(env):
    with a.db(True) as c:
        store=BookingStore(c,'sqlite')
        fixture=seed_export(store)
        assert_export(store,fixture)
        first, _, _, foreign=fixture
        c.execute('UPDATE companion_memory SET goal_id=?,updated=? WHERE user_id=?',(foreign,NOW,first))
        assert personal_export_shared(store,first,NOW)['companion_memory']==[{'enabled':1,'goal_id':None,'intent':None,'updated':None}]
        owner=c.execute("SELECT id FROM users WHERE role='owner'").fetchone()['id']
        for invalid in (owner,0,True,'1',999999):
            with pytest.raises(HTTPException) as error:
                personal_export_shared(store,invalid,NOW)
            assert error.value.status_code==404


def test_http_export_snapshot_and_authorization(env,monkeypatch):
    c=login('client@example.test',env)
    owner=login('owner@example.test',env)
    assert owner.get('/portal/export').status_code==403
    assert TestClient(a.app).get('/portal/export').status_code==401
    with a.db() as db:
        db.execute('PRAGMA journal_mode=WAL')
        uid=db.execute("SELECT id FROM users WHERE email='client@example.test'").fetchone()['id']
    original=BookingStore.rows
    changed=False
    def concurrent_write(store,name,*params):
        nonlocal changed
        result=original(store,name,*params)
        if name=='export_profile' and not changed:
            changed=True
            with a.db(True) as writer:
                writer.execute("INSERT INTO tasks(user_id,title) VALUES(?,'New post-snapshot task')",(uid,))
                writer.execute("UPDATE users SET name='Changed after snapshot' WHERE id=?",(uid,))
        return result
    monkeypatch.setattr(BookingStore,'rows',concurrent_write)
    response=c.get('/portal/export')
    assert response.status_code==200 and changed
    snapshot=response.json()
    assert response.headers['content-disposition']=='attachment; filename="my-synthetic-data.json"'
    assert snapshot['profile']['name']!='Changed after snapshot'
    assert not snapshot['tasks']
    current=c.get('/portal/export').json()
    assert current['profile']['name']=='Changed after snapshot'
    assert current['tasks'][0]['title']=='New post-snapshot task'
