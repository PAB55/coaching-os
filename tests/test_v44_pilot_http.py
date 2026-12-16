"""Full application private TLS boundary regressions (in-process ASGI only)."""
import os

from fastapi.testclient import TestClient
import app as a
from pilot_transport import PilotPolicy, PROVIDER_PREFIXES, PROVIDER_KEYS
from test_workflows import env, token

POLICY=PilotPolicy('100.64.0.10','coach.private.example',8443,('100.64.0.11',))


def configure(monkeypatch):
    for key in tuple(os.environ):
        if key.startswith(PROVIDER_PREFIXES) or key in PROVIDER_KEYS:
            monkeypatch.delenv(key,raising=False)
    monkeypatch.setattr(a,'PILOT_POLICY',POLICY)


def test_private_pilot_login_and_logout(env,monkeypatch):
    configure(monkeypatch)
    with TestClient(a.app,base_url=POLICY.origin,client=(POLICY.peers[0],1234)) as c:
        response=c.get('/login')
        assert response.status_code==200
        assert response.headers['strict-transport-security']=='max-age=86400'
        assert 'secure' in response.headers['set-cookie'].lower()
        fields={'csrf':token(c,'/login'),'email':'owner@example.test','password':env['owner@example.test']}
        assert c.post('/action/login',data=fields,follow_redirects=False).status_code==403
        response=c.post('/action/login',data=fields,headers={'Origin':POLICY.origin},follow_redirects=False)
        assert response.status_code==303
        assert all('secure' in value.lower() for value in response.headers.get_list('set-cookie'))
        assert c.get('/owner').status_code==200
        assert c.get('/connectors').status_code==403
        response=c.post('/action/logout',data={'csrf':token(c,'/owner')},headers={'Origin':POLICY.origin},follow_redirects=False)
        assert response.status_code==303
        assert 'secure' in response.headers['set-cookie'].lower()
        assert c.get('/owner').status_code==401


def test_pilot_rejects_untrusted_requests_and_providers(env,monkeypatch):
    configure(monkeypatch)
    with TestClient(a.app,base_url=POLICY.origin,client=('100.64.0.12',1234)) as c:
        assert c.get('/login').status_code==403
    with TestClient(a.app,base_url=POLICY.origin,client=(POLICY.peers[0],1234)) as c:
        assert c.get('/login',headers={'X-Forwarded-Proto':'https'}).status_code==403
        assert c.get('/login',headers={'Host':'wrong.example:8443'}).status_code==403
        assert c.get('/health').status_code==200
        monkeypatch.setenv('OPENAI_API_KEY','synthetic-not-a-key')
        assert c.get('/health').status_code==503
        monkeypatch.delenv('OPENAI_API_KEY')
        monkeypatch.setattr(a,'MODE','production')
        assert c.get('/health').status_code==503
