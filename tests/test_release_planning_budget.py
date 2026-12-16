import pytest
from planning_budget import request_budget


@pytest.fixture
def goal():
    return {'minutes': 30, 'steps': [{'done': 1, 'minutes': 5}, {'done': 0, 'minutes': 20}]}


@pytest.mark.parametrize('requested,checkin,expected', [(1,None,1),(90,None,20),(15,{'available':5},5),(0,None,0),(30,{'available':0},0)])
def test_bounds(goal,requested,checkin,expected):
    assert request_budget(goal,checkin,requested)=={'request_available':requested,'effective_available':expected}


def test_no_request_and_completed(goal):
    assert request_budget(goal,None,None)=={}
    goal['steps'][1]['done']=1
    assert request_budget(goal,None,10)['effective_available']==0
    assert request_budget(None,None,15)['effective_available']==15


@pytest.mark.parametrize('invalid', [-1,1000,True,'5'])
def test_reject_invalid(goal,invalid):
    with pytest.raises(ValueError):
        request_budget(goal,None,invalid)
