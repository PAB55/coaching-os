"""Shared store parity for tuple/Row SQLite and the scoped feedback API."""
import sqlite3
import pytest
from booking_store import BookingStore
import coaching_feedback as cf
from test_release_feedback_ownership import db, DAY


@pytest.mark.parametrize('row_factory',[None, sqlite3.Row])
def test_shared_feedback_export_summary_and_delete_rollback(db, row_factory):
    db.row_factory=row_factory
    store=BookingStore(db,'sqlite')
    for uid in (1,2):
        current=cf.context(uid,DAY,[{'id':uid*10,'block':15}],{'available':15,'blocker':'time'},'deadline','Synthetic',[1,1])
        cf.save_shared(store,uid,DAY,current,current['token'],'helpful','primary_v1')
    db.commit()
    expected=[{'day':DAY.isoformat(),'goal_id':10,'blocker':'time','rating':'helpful','tactic':'primary_v1'}]
    assert cf.export_shared(store,1)==expected==cf.export(db,1)
    assert cf.summary_shared(store,1,DAY)==cf.summary(db,1,DAY)=={'time':{'not_tried':0,'helpful':1,'not_helpful':0}}
    assert cf.tactic_summary_shared(store,1,DAY)==cf.tactic_summary(db,1,DAY)
    assert cf.prior_for_goal_shared(store,1,DAY,[{'id':10}])=={}
    cf.assert_integrity_shared(store)
    with pytest.raises(RuntimeError,match='rollback'):
        with db:
            cf.delete_shared(store,1)
            assert cf.export_shared(store,1)==[]
            raise RuntimeError('rollback')
    assert cf.export_shared(store,1)==expected
    with db:cf.delete_shared(store,1)
    assert cf.export_shared(store,1)==[]
    assert len(cf.export_shared(store,2))==1
