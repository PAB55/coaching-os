"""Multi-goal plans allocate a single explicit time budget without changing goals."""
from copy import deepcopy
from datetime import date

import pytest
import guidance

TODAY=date(2026,12,16)


@pytest.fixture
def portfolio(monkeypatch):
    goals=[
        {'id':1,'title':'Urgent','minutes':15,'completed':0,'total':1,'steps':[{'title':'Large task','due':'2026-12-15','minutes':40,'done':0}]},
        {'id':2,'title':'Quick','minutes':30,'completed':0,'total':1,'steps':[{'title':'Small task','due':'2026-12-19','minutes':10,'done':0}]},
        {'id':3,'title':'Later','minutes':30,'completed':0,'total':1,'steps':[{'title':'Outline','due':'2026-12-20','minutes':25,'done':0}]},
        {'id':4,'title':'Finished','minutes':30,'completed':1,'total':1,'steps':[{'title':'Done','due':'2026-12-14','minutes':20,'done':1}]},
    ]
    def own(c,uid):
        assert uid==7
        return goals
    monkeypatch.setattr(guidance.planner,'goals',own)
    return goals


@pytest.mark.parametrize('strategy',['deadline','fit','short'])
def test_shared_budget_exhaustive(portfolio,strategy):
    before=deepcopy(portfolio)
    for minutes in range(121):
        rows=guidance.choices(None,7,TODAY,minutes,strategy)
        unchanged=deepcopy(rows)
        plan=guidance.daily_plan(rows,minutes)
        assert rows==unchanged
        blocks=plan['blocks']
        assert len({b['id'] for b in blocks})==len(blocks)
        assert all(0<b['allocated']<=b['block'] and b['id']!=4 for b in blocks)
        assert all(b['estimate_fits']==(b['allocated']>=b['estimate']) for b in blocks)
        assert sum(b['allocated'] for b in blocks)+plan['unused']==minutes
        assert plan['unused']>=0
        assert [b['id'] for b in blocks]==[r['id'] for r in rows][:len(blocks)]
    assert portfolio==before


def test_deadline_and_fit_tradeoff(portfolio):
    deadline=guidance.daily_plan(guidance.choices(None,7,TODAY,20,'deadline'),20)
    assert [(b['id'],b['allocated']) for b in deadline['blocks']]==[(1,15),(2,5)]
    fit=guidance.daily_plan(guidance.choices(None,7,TODAY,20,'fit'),20)
    assert [(b['id'],b['allocated']) for b in fit['blocks']]==[(2,10),(1,10)]
    reply=guidance.priority_reply(None,7,TODAY,20,'fit')
    assert 'trade-off' in reply and 'One shared 20-minute plan' in reply and 'partial start' in reply


def test_no_time_retains_deadline(portfolio):
    assert guidance.daily_plan(guidance.choices(None,7,TODAY,0),0)=={'available':0,'blocks':[],'unused':0}
    reply=guidance.priority_reply(None,7,TODAY,0,'fit')
    assert 'no available time today' in reply and 'Urgent' in reply and '2026-12-15' in reply
    assert 'start with' not in reply and 'One shared' not in reply


def test_unknown_budget_is_not_inferred(portfolio):
    assert guidance.daily_plan(guidance.choices(None,7,TODAY),None) is None
    assert 'alternative blocks, not a combined daily schedule' in guidance.priority_reply(None,7,TODAY,None)


def test_unused_budget_is_not_filled_arbitrarily(portfolio):
    plan=guidance.daily_plan(guidance.choices(None,7,TODAY,120),120)
    assert plan['unused']==70
    assert '70 minutes remain unallocated' in guidance.priority_reply(None,7,TODAY,120)


@pytest.mark.parametrize('invalid',[-1,121,True,'5'])
def test_invalid_budget(invalid):
    with pytest.raises(ValueError):
        guidance.daily_plan([],invalid)
