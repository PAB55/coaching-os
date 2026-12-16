"""Private TLS policy regressions; no real networking or provider calls."""
import pytest
from starlette.requests import Request
from starlette.responses import Response
from pilot_transport import PilotPolicy, secure_cookies, providers_configured

POLICY=PilotPolicy('100.64.0.10','coach.private.example',8443,('100.64.0.11',))


def req(peer='100.64.0.11',host=POLICY.authority,scheme='https',method='GET',path='/',extra=()):
    return Request({'type':'http','scheme':scheme,'method':method,'path':path,'root_path':'',
                    'headers':[(b'host',host.encode()),*extra],'client':(peer,1234),
                    'server':('100.64.0.10',8443),'query_string':b''})


def test_exact_tls_boundary():
    assert POLICY.permits(req())
    assert not POLICY.permits(req(scheme='http'))
    assert not POLICY.permits(req(peer='100.64.0.12'))
    assert not POLICY.permits(req(host='evil.example:8443'))
    assert not POLICY.permits(req(extra=((b'host',POLICY.authority.encode()),)))
    assert not POLICY.permits(req(extra=((b'x-forwarded-for',b'100.64.0.11'),)))
    assert not POLICY.permits(req(extra=((b'forwarded',b'proto=https'),)))
    assert not POLICY.permits(req(path='/mcp'))
    assert not POLICY.permits(req(path='/connectors/issue'))
    assert POLICY.permits(req(peer=POLICY.bind,path='/health'))
    assert not POLICY.permits(req(peer=POLICY.bind))


def test_origin():
    origin=(b'origin',POLICY.origin.encode())
    assert POLICY.permits(req(method='POST',extra=(origin,)))
    assert not POLICY.permits(req(method='POST'))
    assert not POLICY.permits(req(method='POST',extra=((b'origin',b'null'),)))
    assert not POLICY.permits(req(method='POST',extra=(origin,origin)))
    assert not POLICY.permits(req(extra=((b'origin',b'https://evil.example'),)))


@pytest.mark.parametrize('bind,host,peers',[
    ('0.0.0.0','coach.private.example',('100.64.0.11',)),
    ('8.8.8.8','coach.private.example',('100.64.0.11',)),
    ('127.0.0.1','coach.private.example',('100.64.0.11',)),
    ('100.64.0.10','coach.private.example',()),
    ('100.64.0.10','coach.private.example',('0.0.0.0',)),
    ('100.64.0.10','coach.private.example',('100.64.0.10',)),
    ('100.64.0.10','bad/host',('100.64.0.11',)),
    ('100.64.0.10','coach.private.example',('100.64.0.11','100.64.0.11')),
])
def test_unsafe_config(bind,host,peers):
    with pytest.raises(ValueError):
        PilotPolicy(bind,host,8443,peers)


def test_cookie_hardening():
    r=Response()
    r.set_cookie('session','test',httponly=True,samesite='strict')
    r.delete_cookie('anon_csrf')
    r.set_cookie('already','yes',secure=True)
    secure_cookies(r)
    secure_cookies(r)
    assert len(r.headers.getlist('set-cookie'))==3
    for value in r.headers.getlist('set-cookie'):
        assert value.lower().split('; secure').count('')==1 or value.lower().count('; secure')==1


def test_provider_refusal():
    assert providers_configured({'OPENAI_API_KEY':'placeholder'})
    assert providers_configured({'STRIPE_TEST_SECRET_KEY':'placeholder'})
    assert not providers_configured({'OPENAI_API_KEY':'','APP_ENV':'sandbox'})
