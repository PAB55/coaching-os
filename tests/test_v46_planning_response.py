import pytest
from planning_response import next_reply


@pytest.fixture
def goal():
    return {'title': 'Project', 'completed': 1, 'total': 2, 'minutes': 30,
            'steps': [{'done': 1, 'title': 'First', 'minutes': 15, 'due': '2026-12-15'},
                      {'done': 0, 'title': 'Draft outline', 'minutes': 45, 'due': '2026-12-20'}]}


def test_default_and_other_modes_preserve_legacy(goal):
    assert next_reply(goal, 'next', 15, None, {}) is None
    assert next_reply(goal, 'week', 15, None, {'tone': 'warm'}) is None


@pytest.mark.parametrize('available,expected', [(None, 30), (5, 5), (120, 30), (1, 1)])
def test_budget(goal, available, expected):
    reply = next_reply(goal, 'next', available, None, {'tone': 'direct'})
    assert f'Reserve {expected} minutes' in reply
    assert 'Draft outline' in reply and 'First' not in reply
    assert '1 of 2 milestones complete' in reply


def test_no_time(goal):
    reply = next_reply(goal, 'next', 0, None, {'tone': 'warm', 'format': 'example'}, 'Do work now')
    assert 'No available work time' in reply
    assert 'Do work now' not in reply and 'Reserve' not in reply


def test_explicit_preferences_and_obstacle(goal):
    reply = next_reply(goal, 'stuck', 10, 'List missing materials.',
                       {'tone': 'warm', 'detail': 'expanded', 'format': 'checklist', 'accountability': 'autonomy'},
                       'Open the draft and list one section.')
    for fragment in ('manageable', 'List missing materials', 'Open the draft', '45 minutes', 'completion criterion', 'choose a different'):
        assert fragment in reply


def test_brief_and_completion(goal):
    reply = next_reply(goal, 'next', 10, None, {'detail': 'brief', 'accountability': 'structured'})
    assert '45 minutes' not in reply and 'Record what is complete' in reply
    goal['steps'][1]['done'] = 1
    assert next_reply(goal, 'next', 10, None, {'tone': 'warm'}) is None
