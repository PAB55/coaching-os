"""Personalization must not override existing planning constraints."""
import pytest
from planning_response import next_reply


@pytest.fixture
def goal():
    return {'title':'Project','completed':0,'total':1,'minutes':30,'steps':[{'done':0,'title':'Draft outline','minutes':45,'due':'2026-12-15'}]}


def test_overdue_and_checkin_preserved(goal):
    reply=next_reply(goal,'next',5,'List missing materials.',{'tone':'warm'},today='2026-12-16')
    assert 'overdue' in reply and 'List missing materials.' in reply and 'Reserve 5 minutes' in reply


def test_due_today_not_overdue(goal):
    reply=next_reply(goal,'next',None,'List missing materials.',{'tone':'warm'},today='2026-12-15')
    assert 'overdue' not in reply and 'List missing materials.' not in reply


def test_zero_time_still_defers_work(goal):
    reply=next_reply(goal,'next',0,'List missing materials.',{'tone':'warm','format':'example'},'Do work now',today='2026-12-16')
    assert 'No available work time' in reply and 'Reserve' not in reply and 'Do work now' not in reply
