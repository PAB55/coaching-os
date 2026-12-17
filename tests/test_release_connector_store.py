"""SQLite connector store uses the same contract as real PostgreSQL rehearsal."""
import app as a
from booking_store import BookingStore, revoke_companion
import connector_store as cs
from tools.postgres_connector_rehearsal import seed_connector, exercise_connector, denied, NOW
from test_workflows import env


def test_shared_connector_binding_and_read_tools(env):
    with a.db(True) as db:
        store=BookingStore(db,'sqlite')
        fixture=seed_connector(store)
        raw=exercise_connector(store,fixture)
        uid=fixture[0]
        revoke_companion(store,uid,{'id':uid,'role':'client'},'withdraw')
        denied(lambda:cs.principal_shared(store,raw,NOW),401)
        denied(lambda:cs.issue_shared(store,uid,'claude',NOW),403)
