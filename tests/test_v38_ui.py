"""Conversation-first rendering preserves the existing access and privacy gates."""
from test_workflows import env,login
from test_companion import setup,post


def test_client_navigation_and_chat_order(env):
    client=login('client@example.test',env)
    locked=client.get('/companion').text
    assert 'action="/companion/chat"' not in locked
    assert 'href="/companion" aria-current="page"' in locked
    assert '988' in locked
    portal=client.get('/portal').text
    assert 'class="client-launch"' in portal and 'href="/companion">Open companion' in portal
    setup(client,env)
    active=client.get('/companion').text
    chat=active.index('class="companion-chat"');settings=active.index('class="companion-settings"')
    assert chat<active.index('action="/companion/chat"')<settings<active.index('action="/companion/withdraw"')
    assert active.count('action="/companion/withdraw"')==1
    assert '988' in active
    assert post(client,'chat',message='What should I do today?').status_code==200
    assert post(client,'withdraw').status_code==303
    assert 'action="/companion/chat"' not in client.get('/companion').text
