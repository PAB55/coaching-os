"""Actual SQLite app read-model contract, also exercised by PostgreSQL rehearsal."""
from datetime import date

import pytest
import app as a
import planner
import goal_progress
from booking_store import BookingStore
from test_workflows import env

DAY=date(2026,12,16)


def test_goal_reads_are_ordered_owner_scoped_and_reflect_progress(env):
    with a.db(True) as c:
        store=BookingStore(c,'sqlite')
        first=a.one(c,"SELECT id FROM users WHERE email='client@example.test'")['id']
        second=a.one(c,"SELECT id FROM users WHERE email='other@example.test'")['id']
        older=planner.make_plan_shared(store,first,'career',30,15,DAY)
        newer=planner.make_plan_shared(store,first,'routine',30,15,DAY)
        foreign=planner.make_plan_shared(store,second,'career',30,15,DAY)
        assert goal_progress.set_completion(store,first,newer,0,1,DAY)
        result=planner.goals_shared(store,first)
        assert [g['id'] for g in result]==[newer,older]
        assert result==planner.goals(c,first)
        assert result[0]['percent']==17 and result[0]['completed']==1 and result[0]['total']==6
        assert [s['ordinal'] for s in result[0]['steps']]==list(range(6))
        assert planner.lookup_shared(store,first,newer)==result[0]==planner.lookup(c,first,newer)
        assert planner.lookup_shared(store,first,foreign) is None
        assert planner.lookup_shared(store,first,str(newer)) is None
        assert planner.lookup_shared(store,second,newer) is None
        assert planner.lookup_shared(store,second,foreign)['percent']==0


def test_goal_without_steps_is_not_reported_as_complete(env):
    with a.db(True) as c:
        store=BookingStore(c,'sqlite')
        uid=a.one(c,"SELECT id FROM users WHERE email='client@example.test'")['id']
        gid=store.insert_id('goal_insert',uid,'career',30,15,DAY.isoformat(),'2027-01-15','none')
        with pytest.raises(ValueError,match='Goal has no recorded milestones'):
            planner.lookup_shared(store,uid,gid)
