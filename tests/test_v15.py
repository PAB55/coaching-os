import sqlite3, os, pytest
from fastapi.testclient import TestClient
from test_workflows import env,login,token
import app as a, operations as ops

PW='synthetic-only-unique-passphrase'

def test_encrypted_backup_restore_roundtrip(env,tmp_path,monkeypatch):
    c=login('client@example.test',env)
    with a.db(True) as db:
        db.execute("INSERT INTO tasks(user_id,title) SELECT id,'Recovery fixture' FROM users WHERE role='client' LIMIT 1")
    archive=tmp_path/'demo.cos'; restored=tmp_path/'drill.sqlite3'
    assert ops.backup(a.DB,archive,PW)['status']=='encrypted'
    assert b'Recovery fixture' not in archive.read_bytes() and b'example.test' not in archive.read_bytes()
    if os.name=='posix':assert archive.stat().st_mode&0o077==0
    assert ops.verify_or_restore(archive,PW)['counts']['users']==3
    with pytest.raises(ValueError,match='authentication'):ops.verify_or_restore(archive,'different-passphrase-long')
    with pytest.raises(FileExistsError):ops.backup(a.DB,archive,PW)
    with pytest.raises(FileExistsError):ops.verify_or_restore(archive,PW,a.DB)
    assert ops.verify_or_restore(archive,PW,restored)['status']=='restored_offline'
    with sqlite3.connect(restored) as db:
        assert db.execute('SELECT COUNT(*) FROM sessions').fetchone()[0]==0
        assert db.execute("SELECT title FROM tasks").fetchone()[0]=='Recovery fixture'
        assert ops.offline_restore(db)
    monkeypatch.setattr(a,'DB',restored)
    assert c.get('/portal').status_code==401
    assert login('owner@example.test',env).get('/readiness').status_code==200
    monkeypatch.setenv('STRIPE_MEMBERSHIP_MODE','test-only')
    assert c.get('/').status_code==503
    with pytest.raises(RuntimeError,match='Restored drill'):a.init()

def test_tamper_and_invalid_db(env,tmp_path):
    archive=tmp_path/'demo.cos';ops.backup(a.DB,archive,PW)
    data=bytearray(archive.read_bytes());data[-5]^=1;archive.write_bytes(data)
    target=tmp_path/'bad.sqlite3'
    with pytest.raises(ValueError,match='authentication'):ops.verify_or_restore(archive,PW,target)
    assert not target.exists()
    unrelated=tmp_path/'other.sqlite3'
    with sqlite3.connect(unrelated) as db:db.execute('CREATE TABLE fake(x)')
    with pytest.raises(ValueError,match='supported'):ops.backup(unrelated,tmp_path/'bad.cos',PW)

def test_readiness_worker_and_host(env):
    o=login('owner@example.test',env);c=login('client@example.test',env)
    assert 'Not run' in o.get('/readiness').text
    assert c.get('/readiness').status_code==403
    assert o.post('/business/tick',data={'csrf':token(o,'/operations')},follow_redirects=False).status_code==303
    assert 'Recent' in o.get('/readiness').text
    with a.db(True) as db:db.execute('UPDATE operation_runs SET finished=0')
    assert 'Stale' in o.get('/readiness').text
    assert c.get('/',headers={'Host':'localhost:8000:evil'}).status_code==403
