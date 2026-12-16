"""Read-only learning guidance and shared daily plan rendering."""
from datetime import date
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace

import pytest
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
import guidance

TODAY = date(2026, 12, 16)
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def state(monkeypatch):
    goals = [
        {'id': 1, 'domain': 'career', 'title': 'Career search', 'minutes': 30,
         'completed': 0, 'total': 1, 'steps': [{'title': 'Role criteria', 'due': '2026-12-20', 'minutes': 25, 'done': 0}]},
        {'id': 2, 'domain': 'project', 'title': 'Project', 'minutes': 15,
         'completed': 0, 'total': 1, 'steps': [{'title': 'Draft outline', 'due': '2026-12-15', 'minutes': 40, 'done': 0}]},
    ]
    monkeypatch.setattr(guidance.planner, 'goals', lambda c, uid: goals if uid == 1 else [])
    catalog = {key: (title, [('Lesson 1', 'Body', 'Exercise'), ('Lesson 2', 'Body', 'Exercise')])
               for key, title in [('career-v1', 'A career'), ('project-v1', 'Z project'), ('weekly-v1', 'Weekly'), ('custom-v1', 'Custom')]}
    monkeypatch.setitem(sys.modules, 'courses', SimpleNamespace(catalog=lambda c: catalog))
    c = sqlite3.connect(':memory:')
    c.executescript('''CREATE TABLE companion_course_catalog(course TEXT PRIMARY KEY, enabled INTEGER);
        CREATE TABLE companion_enrollments(user_id INTEGER, course TEXT, PRIMARY KEY(user_id,course));
        CREATE TABLE companion_course_progress(user_id INTEGER, course TEXT, lesson INTEGER, PRIMARY KEY(user_id,course,lesson));''')
    c.executemany('INSERT INTO companion_course_catalog VALUES(?,1)', [(key,) for key in catalog])
    yield c, goals
    c.close()


def test_learning_prefers_earliest_pending_deadline(state):
    c, goals = state
    before = c.total_changes
    rows = guidance.learning(c, 1)
    assert [r['course'] for r in rows] == ['project-v1', 'career-v1']
    assert rows[0]['matched_goal'] == 'Project'
    assert rows[0]['matched_task'] == 'Draft outline'
    assert rows[0]['matched_due'] == '2026-12-15'
    assert 'Draft outline (due 2026-12-15)' in guidance.learning_reply(c, 1)
    assert guidance.learning(c, 2) == []
    assert c.total_changes == before


def test_enrollment_priority_and_valid_progress(state):
    c, _ = state
    c.execute("INSERT INTO companion_enrollments VALUES(1,'weekly-v1')")
    c.executemany("INSERT INTO companion_course_progress VALUES(1,'weekly-v1',?)", [(0,), (99,)])
    row = guidance.learning(c, 1)[0]
    assert row['course'] == 'weekly-v1' and row['lesson'] == 'Lesson 2'
    assert row['done'] == 1 and row['matched_goal'] is None
    c.execute("INSERT INTO companion_course_progress VALUES(1,'weekly-v1',1)")
    assert guidance.learning(c, 1)[0]['course'] == 'project-v1'


def test_disabled_completed_and_unmapped_courses(state):
    c, goals = state
    c.execute("UPDATE companion_course_catalog SET enabled=0 WHERE course='project-v1'")
    c.execute("INSERT INTO companion_enrollments VALUES(1,'project-v1')")
    assert [r['course'] for r in guidance.learning(c, 1)] == ['career-v1']
    goals[0]['steps'][0]['done'] = 1
    assert guidance.learning(c, 1) == []
    c.execute("INSERT INTO companion_enrollments VALUES(1,'custom-v1')")
    assert [r['course'] for r in guidance.learning(c, 1)] == ['custom-v1']


def render(rows, available):
    env = Environment(loader=FileSystemLoader(ROOT / 'templates'), undefined=StrictUndefined,
                      autoescape=select_autoescape(['html']))
    return env.get_template('daily_plan.html').render(comparison=rows, available=available,
                                                      allocation=guidance.daily_plan(rows, available))


@pytest.mark.parametrize('available', [None, 0, 20, 120])
def test_plan_render_states(state, available):
    c, _ = state
    rows = guidance.choices(c, 1, TODAY, available)
    html = render(rows, available)
    assert 'Individual goal alternatives' in html
    if available is None:
        assert 'not a combined schedule' in html and 'Shared daily plan' not in html
    elif available == 0:
        assert '0 of 0 minutes allocated' in html and 'nothing is assigned today' in html
        assert '<progress' not in html and '<ol>' not in html
    elif available == 20:
        assert '20 of 20 minutes allocated' in html and 'Project — 15 minutes' in html
        assert 'Career search — 5 minutes' in html and 'Partial start' in html
    else:
        assert '40 of 120 minutes allocated' in html and '80 minutes unallocated' in html


def test_plan_tradeoff_and_empty_state(state):
    c, _ = state
    rows = guidance.choices(c, 1, TODAY, 25, 'fit')
    assert 'trade-off' in render(rows, 25)
    assert 'No unfinished milestones to allocate' in render([], 10)


def test_plan_escapes_labels(state):
    c, goals = state
    goals[1]['title'] = '<script>alert(1)</script>'
    html = render(guidance.choices(c, 1, TODAY, 15), 15)
    assert '<script>' not in html and '&lt;script&gt;' in html
