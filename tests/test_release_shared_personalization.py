"""Direct and resumed planning share one preference-aware policy."""
from datetime import date
from copy import deepcopy

import pytest
import planner
from planning_response import contextual_answer

TODAY = date(2026, 12, 16)
PREFS = {'tone':'warm','detail':'expanded','format':'checklist','accountability':'structured'}


@pytest.fixture
def goal():
    return {'title':'Project','completed':0,'total':1,'percent':0,'minutes':30,
            'due':'2026-12-20','blocker':'clarity',
            'steps':[{'done':0,'title':'Draft outline','minutes':45,'due':'2026-12-15'}]}


@pytest.mark.parametrize('mode',['next','stuck'])
@pytest.mark.parametrize('available',[0,1,5,90,None])
def test_shared_policy_preserves_budget_and_context(goal,mode,available):
    calls=[]
    def example(g,kind,limit,prefs):
        calls.append((kind,limit,prefs))
        return 'EXAMPLE'
    checkin=None if available is None else {'available':available,'blocker':'resources'}
    before=deepcopy(goal)
    result=contextual_answer(goal,mode,TODAY,checkin,PREFS,example)
    assert goal==before
    assert 'manageable' in result and 'Draft outline' in result and '2026-12-15' in result and 'overdue' in result
    if available==0:
        assert 'No available work time' in result and 'Reserve' not in result and 'EXAMPLE' not in result
        assert not calls and planner.BLOCKERS['resources'] not in result
    else:
        assert f'Reserve {min(30,available if available is not None else 30)} minutes' in result
        assert 'EXAMPLE' in result and 'completion criterion' in result
        assert calls==[('first_action',available,{'tone':'default','detail':'default','format':'checklist','accountability':'default'})]
        if available is not None:
            assert planner.BLOCKERS['resources'] in result
        elif mode=='stuck':
            assert planner.BLOCKERS['clarity'] in result


@pytest.mark.parametrize('mode',['week','progress'])
def test_nonpersonalized_modes_preserve_context(goal,mode):
    checkin={'available':5,'blocker':'resources'}
    assert contextual_answer(goal,mode,TODAY,checkin,PREFS,lambda *args:pytest.fail('unexpected example'))==planner.checked_reply(goal,mode,TODAY,checkin)


@pytest.mark.parametrize('prefs',[None,{}, {'tone':'default'}])
def test_default_policy_unchanged(goal,prefs):
    checkin={'available':5,'blocker':'resources'}
    assert contextual_answer(goal,'next',TODAY,checkin,prefs)==planner.checked_reply(goal,'next',TODAY,checkin)


def test_completed_goal_never_generates_example(goal):
    goal['steps'][0]['done']=1
    goal.update(completed=1,percent=100)
    assert 'completed every milestone' in contextual_answer(goal,'next',TODAY,{'available':5,'blocker':'none'},PREFS,lambda *args:pytest.fail('unexpected example'))
