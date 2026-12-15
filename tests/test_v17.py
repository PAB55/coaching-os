import json
import sqlite3
from fastapi.testclient import TestClient
from test_workflows import env, login, token
import app as a
import release_check


def test_reject_nonlocal_peers_and_protect_errors(env, monkeypatch):
    remote = TestClient(a.app, client=('203.0.113.20', 12345))
    r = remote.get('/', headers={'host': 'localhost:8000', 'x-forwarded-for': '127.0.0.1'})
    assert r.status_code == 403 and r.headers['cache-control'] == 'no-store'
    local = TestClient(a.app, base_url='http://localhost:8000', client=('127.0.0.1', 12345))
    assert local.get('/health').status_code == 200
    assert local.get('/health', headers={'host': 'testserver'}).status_code == 403
    monkeypatch.setattr(a, 'MODE', 'production')
    r = local.get('/health')
    assert r.status_code == 503 and 'frame-ancestors' in r.headers['content-security-policy']


def test_non_ascii_tokens_are_denied_not_server_errors(env):
    c = login('client@example.test', env)
    for route in ('/action/logout', '/security/start', '/business/tick', '/companion/chat', '/library/toggle'):
        assert c.post(route, data={'csrf': 'é☃'}).status_code == 403, route
    anon = TestClient(a.app)
    token(anon, '/login')
    assert anon.post('/action/login', data={'csrf': '☃', 'email':'client@example.test'}).status_code == 403


def test_bounded_streaming_forms(env):
    c = TestClient(a.app)
    assert c.post('/action/login', content=b'x'*16385, headers={'content-type':'application/x-www-form-urlencoded'}).status_code == 413
    def chunks():
        yield b'x'*9000
        yield b'x'*9000
        yield b'x'*9000
    assert c.post('/action/login', content=chunks(), headers={'content-type':'application/x-www-form-urlencoded'}).status_code == 413
    assert c.post('/action/login', content=b'x', headers={'content-length':'garbage','content-type':'application/x-www-form-urlencoded'}).status_code == 400
    assert c.post('/action/login', content=b'x', headers={'content-length':'2','content-type':'application/x-www-form-urlencoded'}).status_code == 400


def test_read_only_preflight_never_enables_production(env, monkeypatch, tmp_path):
    original = a.DB.read_bytes()
    r = release_check.inspect(a.DB)
    assert r['checks']['database_integrity_and_synthetic_accounts'] and not r['production_ready']
    assert a.DB.read_bytes() == original
    assert 'owner@example.test' not in json.dumps(r)
    monkeypatch.setenv('STRIPE_MEMBERSHIP_MODE','test-only')
    assert not release_check.inspect(a.DB)['sandbox_preflight_passed']
    missing = tmp_path/'missing.sqlite3'
    assert not release_check.inspect(missing)['sandbox_preflight_passed'] and not missing.exists()
    with sqlite3.connect(a.DB) as db:
        db.execute("UPDATE users SET email='someone@example.com' WHERE role='owner'")
    assert not release_check.inspect(a.DB)['checks']['database_integrity_and_synthetic_accounts']
