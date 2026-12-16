"""Adaptive recommendations remain bounded and grounded in explicit input."""
from copy import deepcopy
import pytest
from adaptive_coaching import recommend


@pytest.fixture
def rows():
    return [{'title':'Project','task':'Draft outline','due':'2026-12-15','overdue':True,
             'block':15,'estimate':40}]


HISTORY={'recurring':[{'blocker':'time','days':3}]}


@pytest.mark.parametrize('available,expected',[(1,1),(5,5),(15,15),(120,15)])
def test_budget_and_partial_start(rows,available,expected):
    before=deepcopy(rows)
    answer=recommend(rows,{'available':available,'blocker':'clarity'},HISTORY)
    assert f'Suggested work block: {expected} minutes' in answer
    assert 'partial start' in answer and 'overdue' in answer
    assert 'one sentence' in answer and 'selected time' not in answer
    assert rows==before


def test_zero_budget(rows):
    answer=recommend(rows,{'available':0,'blocker':'time'},HISTORY,{'format':'checklist'})
    assert 'No work is assigned' in answer and 'overdue' in answer
    assert 'Checklist' not in answer and 'Suggested work block' not in answer


def test_missing_checkin(rows):
    answer=recommend(rows,None,HISTORY)
    assert 'available time is unknown' in answer and 'selected time on 3' in answer
    assert 'Suggested work block' not in answer


def test_current_none_overrides_history(rows):
    answer=recommend(rows,{'available':5,'blocker':'none'},HISTORY)
    assert 'selected time' not in answer and 'current check-in identifies' not in answer
    assert 'one concrete part' in answer


@pytest.mark.parametrize('blocker,fragment',[('time','small part'),('clarity','one sentence'),('resources','missing resource'),('schedule','workable time')])
def test_explicit_obstacle(rows,blocker,fragment):
    assert fragment in recommend(rows,{'available':5,'blocker':blocker},HISTORY)


def test_preferences(rows):
    answer=recommend(rows,{'available':5,'blocker':'resources'},HISTORY,
                     {'tone':'warm','format':'checklist','accountability':'autonomy','detail':'expanded'})
    for fragment in ('manageable','Checklist','Choose whether','deadline unchanged'):
        assert fragment in answer


def test_completed_goals():
    assert 'No unfinished milestones' in recommend([],None,HISTORY)
