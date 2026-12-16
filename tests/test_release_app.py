"""Full application regressions; mock AI transport, never use live providers."""
import app as a
import intelligence as ai
from release_version import VERSION
from test_workflows import env, login
from test_companion import setup, post
from test_intelligence import config


def test_release_display(env):
    client=login('owner@example.test',env)
    assert a.app.version==VERSION
    assert 'Coaching OS v'+VERSION in client.get('/owner').text


def test_explicit_budget_in_provider_snapshot(env,monkeypatch):
    config(monkeypatch)
    client=login('client@example.test',env)
    setup(client,env)
    calls=[]
    def generate(text,ctx):
        calls.append(ctx)
        return 'ok','Use five minutes to outline one practical action.'
    monkeypatch.setattr(ai,'generate',generate)
    before=client.get('/portal/export').json()['companion_goals']
    response=post(client,'chat',message='I can spare 5 minutes. What should I do first?',generate='yes')
    assert response.status_code==200 and 'Use five minutes' in response.text
    assert calls[0]['request_available']==5
    assert calls[0]['effective_available']==5
    assert client.get('/portal/export').json()['companion_goals']==before
