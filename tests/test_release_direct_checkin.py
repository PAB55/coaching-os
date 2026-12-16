"""Direct chat planning respects the current check-in and goal state."""
from datetime import date

import pytest
from planner import BLOCKERS, checked_reply, contextual_reply

TODAY = date(2026, 12, 16)


@pytest.fixture
def goal():
    return {'title':'Project','completed':0,'total':1,'percent':0,'minutes':30,
            'due':'2026-12-20','blocker':'clarity',
            'steps':[{'done':0,'title':'Draft outline','minutes':45,'due':'2026-12-15'}]}


@pytest.mark.parametrize('intent',['next','stuck','week','progress'])
@pytest.mark.parametrize('available',[0,5,60])
def test_direct_checkin_budget(goal,intent,available):
    result=checked_reply(goal,intent,TODAY,{'available':available,'blocker':'resources'})
    assert 'Draft outline' in result and 'overdue' in result and '2026-12-15' in result
    if available==0:
        assert 'no available time today' in result
        assert 'Start with' not in result and 'Reserve' not in result
        assert BLOCKERS['resources'] not in result
    elif intent in ('next','stuck'):
        assert f'Reserve {min(available,30)} minutes today' in result
        assert BLOCKERS['resources'] in result
    else:
        assert f'Start with a {min(available,30)}-minute block' in result


@pytest.mark.parametrize('intent',['next','stuck','week','progress'])
def test_completed_goal_takes_precedence(goal,intent):
    goal['steps'][0]['done']=1
    goal.update(completed=1,percent=100)
    result=checked_reply(goal,intent,TODAY,{'available':0,'blocker':'resources'})
    assert 'completed every milestone' in result and 'defer' not in result


def test_no_checkin_keeps_original_behavior(goal):
    assert checked_reply(goal,'next',TODAY,None)==contextual_reply(goal,'next',TODAY)


def test_no_goal():
    assert checked_reply(None,'next',TODAY,{'available':5,'blocker':'none'})==contextual_reply(None,'next',TODAY)
