from test_workflows import env, login
from test_companion import setup, post


def test_voice_controls_remain_gated_and_opt_in(env):
    client = login('client@example.test', env)
    assert 'id="voice-controls"' not in client.get('/companion').text
    setup(client, env)
    active = client.get('/companion').text
    assert 'id="voice-controls"' in active
    assert 'id="voice-consent"' in active
    assert 'id="voice-dictate" disabled' in active
    assert 'id="voice-stop" disabled' in active
    assert 'does not record audio or automatically send a transcript' in active
    assert post(client, 'withdraw').status_code == 303
    assert 'id="voice-controls"' not in client.get('/companion').text
