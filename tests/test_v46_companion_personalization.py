"""Integration regression for opted-in local next-step personalization."""
from test_workflows import env, login
from test_companion import post, setup


def test_preferences_apply_to_local_next_steps(env):
    client=login('client@example.test',env)
    setup(client,env)
    assert post(client,'preferences',tone='warm',detail='expanded',format='checklist',accountability='autonomy').status_code==303
    response=post(client,'chat',message='What should I work on today?')
    assert response.status_code==200
    assert 'We can keep this manageable' in response.text
    assert 'Choose one recurring activity and what counts as done' in response.text
    assert 'You can choose a different work block' in response.text
    assert post(client,'preferences_clear').status_code==303
    response=post(client,'chat',message='What should I work on today?')
    assert response.status_code==200
    assert 'We can keep this manageable' not in response.text
