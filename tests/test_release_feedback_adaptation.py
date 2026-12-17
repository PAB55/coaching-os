"""Feedback adaptation offers a choice without ranking intervention effectiveness."""
from datetime import date, timedelta
import sqlite3

import pytest
from adaptive_coaching import recommend, ACTIONS, ALTERNATIVES
from coaching_feedback import prior_for_goal, context

DAY = date(2026, 12, 16)
ROWS = [{'id':10,'title':'Project','task':'Draft outline','due':'2026-12-15',
         'overdue':True,'block':15,'estimate':40}]
HISTORY = {'recurring':[]}


def response(blocker='time', available=5, feedback=None, prefs=None):
    checkin = None if available is None else {'available':available,'blocker':blocker}
    return recommend(ROWS,checkin,HISTORY,prefs,feedback)


@pytest.mark.parametrize('ratings',[{}, {'not_helpful':1}, {'not_helpful':2,'helpful':2},
    {'not_helpful':2,'helpful':3}, {'not_tried':14}])
def test_no_alternative_on_sparse_or_mixed_feedback(ratings):
    assert response(feedback={'time':ratings}) == response()


@pytest.mark.parametrize('blocker',list(ALTERNATIVES))
def test_repeated_negative_feedback_offers_one_choice(blocker):
    answer = response(blocker,feedback={blocker:{'not_helpful':2,'helpful':1}},prefs={'format':'checklist'})
    assert ACTIONS[blocker] in answer and ALTERNATIVES[blocker] in answer
    assert 'Choose only one approach within the same block' in answer
    assert 'do not establish which tactic works' in answer
    assert '5 minutes' in answer and 'overdue' in answer and 'partial start' in answer


@pytest.mark.parametrize('available',[None,0])
def test_no_assignment_without_available_time(available):
    assert response(available=available,feedback={'time':{'not_helpful':4}}) == response(available=available)


def test_current_obstacle_has_precedence():
    assert response('clarity',feedback={'time':{'not_helpful':4}}) == response('clarity')
    assert recommend([],None,HISTORY,feedback={'time':{'not_helpful':4}}).startswith('No unfinished milestones')


def test_prior_window_scope_and_same_day_stability():
    c = sqlite3.connect(':memory:')
    c.execute('CREATE TABLE companion_goals(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL)')
    c.execute('INSERT INTO companion_goals VALUES(10,1),(20,1)')
    c.execute('CREATE TABLE companion_coaching_feedback(user_id INTEGER,day TEXT,goal_id INTEGER,blocker TEXT,rating TEXT,PRIMARY KEY(user_id,day))')
    def add(uid,offset,goal,blocker='time',rating='not_helpful'):
        c.execute('INSERT INTO companion_coaching_feedback VALUES(?,?,?,?,?)',(uid,(DAY+timedelta(days=offset)).isoformat(),goal,blocker,rating))
    add(1,-15,10); add(1,-14,10); add(1,-1,10); add(1,-2,20); add(2,-3,10)
    add(1,-4,10,'clarity','helpful'); add(1,1,10)
    before = prior_for_goal(c,1,DAY,ROWS)
    assert before == {'time':{'not_tried':0,'helpful':0,'not_helpful':2},'clarity':{'not_tried':0,'helpful':1,'not_helpful':0}}
    checkin = {'available':5,'blocker':'time'}
    def token(feedback):
        return context(1,DAY,ROWS,checkin,'deadline',response(feedback=feedback),[1,1])['token']
    add(1,0,10,rating='helpful')
    after = prior_for_goal(c,1,DAY,ROWS)
    assert after == before and token(after)==token(before)
    assert prior_for_goal(c,3,DAY,ROWS)=={} and prior_for_goal(c,1,DAY,[])=={}
    c.execute('DELETE FROM companion_coaching_feedback WHERE user_id=1')
    assert prior_for_goal(c,1,DAY,ROWS)=={}
    assert token({}) != token(before)
    c.close()
