"""Owner-only action board integration; synthetic fixture only."""
import app as a
from test_workflows import env, login


def test_owner_action_board(env):
    owner=login('owner@example.test',env)
    client=login('client@example.test',env)
    with a.db(True) as db:
        lead=a.one(db,'SELECT id FROM leads LIMIT 1')
        db.execute('INSERT INTO tasks(lead_id,title) VALUES(?,?)',(lead['id'],'Synthetic follow-up'))
    response=owner.get('/assistant')
    assert response.status_code==200
    assert 'Your next actions' in response.text
    assert 'Review open lead follow-ups' in response.text
    assert '/owner?tab=overview#owner-action-queue' in response.text
    assert 'id="owner-action-queue"' in owner.get('/owner?tab=overview').text
    assert 'Synthetic follow-up' not in response.text
    assert client.get('/assistant').status_code==403
