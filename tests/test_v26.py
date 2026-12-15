import json
import os
from pathlib import Path
import socket
import sqlite3
import stat
import subprocess
import sys
import time
import pytest

ROOT=Path(__file__).resolve().parents[1]
pytestmark=pytest.mark.skipif(sys.platform!='linux',reason='Private staging targets Linux.')


def run(directory,command,*args,env=None):
    clean={k:v for k,v in os.environ.items() if not k.startswith(('STRIPE_','COMPANION_','EMAIL_','RESEND_','ONBOARDING_')) and k not in ('APP_ENV','OPENAI_API_KEY','ANTHROPIC_API_KEY')}
    clean.update(env or {})
    return subprocess.run([sys.executable,'staging.py',command,'--directory',str(directory),*args],cwd=ROOT,env=clean,capture_output=True,text=True,timeout=15)


def directory(tmp_path):
    d=tmp_path/'staging';d.mkdir(mode=0o700);return d


def test_staging_init_is_private_and_non_overwriting(tmp_path):
    d=directory(tmp_path)
    r=run(d,'init');assert r.returncode==0,r.stderr
    credentials=d/'demo-credentials.json';original=credentials.read_bytes()
    assert 'owner@example.test' in json.loads(original)
    assert 'owner@example.test' not in r.stdout+r.stderr
    for f in (credentials,d/'staging.sqlite3',d/'runtime.lock'):
        assert stat.S_IMODE(f.stat().st_mode)==0o600
    assert run(d,'init').returncode==1
    assert credentials.read_bytes()==original
    with sqlite3.connect(d/'staging.sqlite3') as c:
        assert c.execute('SELECT count(*) FROM users').fetchone()[0]==3


def test_staging_refuses_providers_public_mode_unsafe_paths(tmp_path):
    d=directory(tmp_path)
    for config in ({'APP_ENV':'production'},{'STRIPE_TEST_SECRET_KEY':'test-placeholder'},{'OPENAI_API_KEY':'test-placeholder'}):
        assert run(d,'init',env=config).returncode==1
    assert not (d/'staging.sqlite3').exists()
    d.chmod(0o755);assert run(d,'init').returncode==1
    d.chmod(0o700)
    target=tmp_path/'outside';target.write_text('do not modify')
    (d/'staging.sqlite3').symlink_to(target)
    assert run(d,'init').returncode==1 and target.read_text()=='do not modify'


def test_staging_rejects_invalid_database_and_duplicate_runtime(tmp_path):
    import staging
    d=directory(tmp_path);assert run(d,'init').returncode==0
    with staging.lock(d):
        assert run(d,'serve').returncode==1
    with sqlite3.connect(d/'staging.sqlite3') as c:
        c.execute("UPDATE users SET email='real@example.com' WHERE role='owner'")
    assert run(d,'serve').returncode==1
    assert run(d,'check').returncode==1


def test_actual_staging_service_worker_and_restart(tmp_path):
    d=directory(tmp_path);assert run(d,'init').returncode==0
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    args=['--port',str(port),'--interval','5']
    creds=(d/'demo-credentials.json').read_bytes()
    env={k:v for k,v in os.environ.items() if not k.startswith(('STRIPE_','COMPANION_','EMAIL_','RESEND_','ONBOARDING_')) and k not in ('APP_ENV','OPENAI_API_KEY','ANTHROPIC_API_KEY')}
    for attempt in range(2):
        proc=subprocess.Popen([sys.executable,'staging.py','serve','--directory',str(d),*args],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(30):
                assert proc.poll() is None
                r=run(d,'check',*args)
                if r.returncode==0:break
                time.sleep(.15)
            else:pytest.fail('Staging health did not become ready')
            assert json.loads(r.stdout)=={'web':'healthy','worker':'recent','production_ready':False}
            with sqlite3.connect(d/'staging.sqlite3') as c:
                heartbeat=c.execute("SELECT finished FROM operation_runs WHERE kind='local_reminders'").fetchone()[0]
            if attempt==0:
                # Verify automatic processing, not merely the startup tick.
                for _ in range(35):
                    time.sleep(.2)
                    with sqlite3.connect(d/'staging.sqlite3') as c:
                        if c.execute("SELECT finished FROM operation_runs WHERE kind='local_reminders'").fetchone()[0]>heartbeat:break
                else:pytest.fail('Worker did not tick automatically')
                with sqlite3.connect(d/'staging.sqlite3') as c:
                    c.execute("UPDATE settings SET value='Persisted synthetic brand' WHERE key='brand'")
            else:
                with sqlite3.connect(d/'staging.sqlite3') as c:
                    assert c.execute("SELECT value FROM settings WHERE key='brand'").fetchone()[0]=='Persisted synthetic brand'
            assert run(d,'serve',*args).returncode==1
        finally:
            proc.terminate();proc.wait(timeout=15)
        assert (d/'demo-credentials.json').read_bytes()==creds
    assert run(d,'check',*args).returncode==1
