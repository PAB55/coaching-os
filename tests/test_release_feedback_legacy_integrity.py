"""Full synthetic database tests for pre-existing inconsistent feedback rows."""
from datetime import date, timedelta
import sqlite3

import app as a
import coaching_feedback as cf
import operations
import planner
import release_check
import pytest
from test_workflows import env, login, token

DAY = date(2026, 12, 16)


@pytest.fixture
def feedback(env):
    with a.db(True) as c:
        clients = [a.one(c, 'SELECT id FROM users WHERE email=?', email)['id']
                   for email in ('client@example.test', 'other@example.test')]
        goals = [planner.make_plan(c, uid, 'career', 30, 15, DAY-timedelta(days=3)) for uid in clients]
        for uid, gid in zip(clients, goals):
            day = (DAY - timedelta(days=1)).isoformat()
            c.execute('INSERT INTO companion_checkins VALUES(?,?,?,?,?,?)', (uid, day, 15, 0, 'planned', 'time'))
            c.execute('INSERT INTO companion_coaching_feedback(user_id,day,goal_id,blocker,rating,token,tactic) VALUES(?,?,?,?,?,?,?)',
                      (uid, day, gid, 'time', 'helpful', 'synthetic', 'primary_v1'))
    return clients, goals


def inject_inconsistent(feedback):
    (uid, _), (_, foreign_goal) = feedback
    day = (DAY - timedelta(days=2)).isoformat()
    with a.db(True) as c:
        c.execute('INSERT INTO companion_checkins VALUES(?,?,?,?,?,?)', (uid, day, 15, 0, 'planned', 'time'))
        # Simulate an imported legacy row that satisfies both separate foreign keys.
        c.execute('INSERT INTO companion_coaching_feedback(user_id,day,goal_id,blocker,rating,token,tactic) VALUES(?,?,?,?,?,?,?)',
                  (uid, day, foreign_goal, 'time', 'not_helpful', 'synthetic', 'alternative_v1'))
        assert c.execute('PRAGMA foreign_key_check').fetchone() is None


def test_read_paths_ignore_mismatched_legacy_goal_without_mutation(env, feedback):
    inject_inconsistent(feedback)
    (first, second), (own_goal, foreign_goal) = feedback
    with a.db() as c:
        assert cf.summary(c, first, DAY) == {'time': {'not_tried':0, 'helpful':1, 'not_helpful':0}}
        assert cf.tactic_summary(c, first, DAY) == {'time': {'primary_v1': {'not_tried':0, 'helpful':1, 'not_helpful':0}}}
        assert cf.prior_for_goal(c, first, DAY, [{'id':foreign_goal}]) == {}
        assert cf.prior_for_goal(c, first, DAY, [{'id':own_goal}])['time']['helpful'] == 1
        assert cf.summary(c, second, DAY)['time']['helpful'] == 1
    for email, goal in zip(('client@example.test', 'other@example.test'), (own_goal, foreign_goal)):
        rows = login(email, env).get('/portal/export').json()['companion_coaching_feedback']
        assert len(rows) == 1 and rows[0]['goal_id'] == goal and rows[0]['rating'] == 'helpful'
        assert 'token' not in rows[0]
    with a.db() as c:
        assert c.execute('SELECT count(*) FROM companion_coaching_feedback').fetchone()[0] == 3
    # Privacy deletion remains accessible without entitlement and removes all of
    # this client's feedback, including the excluded legacy row.
    client = login('client@example.test', env)
    response = client.post('/development/feedback_delete', data={'csrf':token(client, '/portal'), 'confirm':'yes'}, follow_redirects=False)
    assert response.status_code == 303
    with sqlite3.connect(a.DB) as c:
        assert c.execute('SELECT user_id FROM companion_coaching_feedback').fetchall() == [(second,)]
        operations.validate(c)


def test_inconsistent_feedback_refuses_preflight_and_encrypted_backup(feedback, tmp_path):
    inject_inconsistent(feedback)
    with sqlite3.connect(a.DB) as c:
        with pytest.raises(ValueError, match='Feedback goal ownership integrity check failed'):
            operations.validate(c)
    report = release_check.inspect(a.DB)
    assert not report['checks']['database_integrity_and_synthetic_accounts']
    assert not report['sandbox_preflight_passed']
    archive = tmp_path/'refused.cos'
    with pytest.raises(ValueError, match='Feedback goal ownership integrity check failed'):
        operations.backup(a.DB, archive, 'synthetic-only-unique-passphrase')
    assert not archive.exists()
    with sqlite3.connect(a.DB) as c:
        assert c.execute('SELECT count(*) FROM companion_coaching_feedback').fetchone()[0] == 3


def test_valid_feedback_and_pre_feedback_legacy_database_pass(feedback):
    with sqlite3.connect(a.DB) as c:
        operations.validate(c)
        c.execute('DROP TABLE companion_coaching_feedback')
        operations.validate(c)
