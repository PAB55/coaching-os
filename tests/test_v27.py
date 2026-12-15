import importlib.util
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import sqlite3
import stat
import subprocess
import sys
import time
import httpx
import pytest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('turnkey',ROOT/'tools/turnkey.py')
t=importlib.util.module_from_spec(spec);spec.loader.exec_module(t)

@pytest.fixture
def project(tmp_path):
    return Path(shutil.copytree(ROOT,tmp_path/'project',ignore=shutil.ignore_patterns('.git','.venv','.coaching-*','__pycache__','.pytest_cache','data','previews')))

def run(root,*args,env=None):
    return subprocess.run([sys.executable,'tools/turnkey.py',*args],cwd=root,env=env,capture_output=True,text=True,timeout=30)

def test_turnkey_environment_and_digest(monkeypatch,tmp_path):
    for k in ('STRIPE_TEST_SECRET_KEY','COMPANION_OPENAI_API_KEY','OPENAI_API_KEY','RESEND_TEST_KEY','COACH_DB','EMAIL_TEST_MODE','PYTHONPATH','APP_ENV'):
        monkeypatch.setenv(k,'dummy')
    env=t.clean_env();assert env['APP_ENV']=='sandbox'
    assert not set(('STRIPE_TEST_SECRET_KEY','COMPANION_OPENAI_API_KEY','OPENAI_API_KEY','RESEND_TEST_KEY','COACH_DB','EMAIL_TEST_MODE','PYTHONPATH')) & env.keys()
    (tmp_path/'app.py').write_text('a');before=t.source_digest(tmp_path)
    d=t.workspace(tmp_path);(d/'demo-credentials.json').write_text('synthetic fixture')
    assert t.source_digest(tmp_path)==before
    (tmp_path/'app.py').write_text('b');assert t.source_digest(tmp_path)!=before
    with t.exclusive(d):
        with pytest.raises(ValueError):
            with t.exclusive(d):pass

def test_turnkey_failure_receipt(monkeypatch,tmp_path):
    d=t.workspace(tmp_path);calls=[]
    def invoke(exe,args):
        calls.append(args)
        if args==['tools/coachctl.py','verify']:raise subprocess.CalledProcessError(1,args)
    monkeypatch.setattr(t,'invoke',invoke)
    with pytest.raises(subprocess.CalledProcessError):t.setup(sys.executable,d)
    receipt=t.status(d)
    assert receipt['dependencies']=='passed' and receipt['local_verification']=='failed'
    assert receipt['demo']=='not_run' and receipt['commercial_ready'] is False
    assert len(calls)==2 and not (d/'runtime.lock').exists()

def test_actual_turnkey_idempotent_and_private(project):
    env=os.environ|{'STRIPE_TEST_SECRET_KEY':'synthetic-placeholder','COACH_DB':str(project/'do-not-touch.sqlite3'),'APP_ENV':'production'}
    args=('setup','--current-python','--skip-verification')
    first=run(project,*args,env=env);assert first.returncode==0,first.stderr
    d=project/'.coaching-turnkey';f=d/'demo-credentials.json';original=f.read_bytes();creds=json.loads(original)
    assert set(creds)=={'owner@example.test','client@example.test','other@example.test'}
    assert all(p not in first.stdout+first.stderr for p in creds.values())
    if os.name=='posix':
        assert (stat.S_IMODE(d.stat().st_mode) & 0o777)==0o700
        assert all(stat.S_IMODE(x.stat().st_mode)==0o600 for x in (f,d/'owner.sqlite3',d/'setup-status.json'))
    assert not (project/'do-not-touch.sqlite3').exists()
    second=run(project,*args,env=env);assert second.returncode==0,second.stderr
    assert f.read_bytes()==original and all(p not in second.stdout+second.stderr for p in creds.values())
    report=json.loads(run(project,'status').stdout)
    assert report['source_matches'] and report['local_verification']=='not_run' and not report['commercial_ready']
    with sqlite3.connect(d/'owner.sqlite3') as c:c.execute("UPDATE users SET email='real@example.com' WHERE role='owner'")
    assert run(project,*args).returncode==1
    assert f.read_bytes()==original

@pytest.mark.skipif(os.name!='posix',reason='POSIX process-group cleanup in this test.')
def test_turnkey_actual_service(project):
    assert run(project,'setup','--current-python','--skip-verification').returncode==0
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    proc=subprocess.Popen([sys.executable,'tools/turnkey.py','serve','--current-python','--port',str(port)],cwd=project,env=os.environ|{'OPENAI_API_KEY':'synthetic-placeholder'},start_new_session=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=f'http://127.0.0.1:{port}',timeout=2,trust_env=False) as c:
            for _ in range(50):
                assert proc.poll() is None
                try:
                    r=c.get('/health')
                    if r.status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.2)
            else:pytest.fail('No local HTTP response')
            assert r.json()=={'status':'ok','mode':'sandbox','live':False}
            assert c.get('/login').status_code==200
            assert c.get('/health',headers={'Host':'not-local.invalid'}).status_code==403
            assert run(project,'setup','--current-python','--skip-verification').returncode==1
    finally:
        os.killpg(proc.pid,signal.SIGINT);proc.wait(timeout=15)
    assert not (project/'.coaching-turnkey'/'runtime.lock').exists()
