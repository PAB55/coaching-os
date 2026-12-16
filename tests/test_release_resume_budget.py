"""Resumed planning must not contradict the current work budget."""
from datetime import date

import pytest
from planner import contextual_reply

TODAY = date(2026, 12, 16)


@pytest.fixture
def goal():
    return {'title':'Project','completed':0,'total':1,'percent':0,'minutes':30,
            'due':'2026-12-20','blocker':'clarity',
            'steps':[{'done':0,'title':'Draft outline','minutes':45,'due':'2026-12-15'}]}


@pytest.mark.parametrize('focus',['next','stuck','week','progress'])
@pytest.mark.parametrize('available,expected',[(None,30),(5,5),(60,30),(0,None)])
def test_resume_budget(goal,focus,available,expected):
    reply=contextual_reply(goal,focus,TODAY,available=available)
    assert 'Draft outline' in reply and 'overdue' in reply
    assert '45 min total' in reply
    if expected is None:
        assert 'no available time today' in reply and 'Start with' not in reply
        assert 'three-item checklist before starting' not in reply
    else:
        assert f'Start with a {expected}-minute block' in reply
        assert ('based on your check-in' in reply)==(available is not None)


def test_resume_completed_goal(goal):
    goal['steps'][0]['done']=1
    goal.update(completed=1,percent=100)
    reply=contextual_reply(goal,'progress',TODAY,available=0)
    assert 'completed every milestone' in reply and 'Start with' not in reply
