"""Same authorization, progress, roadmap and reminder contract as PostgreSQL."""
import app as a
from booking_store import BookingStore
from tools.postgres_development_rehearsal import seed, exercise
from test_workflows import env,login
from test_companion import setup
from test_engagement import post as dev
import onboarding


def test_shared_development_contract(env):
    with a.db(True) as db:
        store=BookingStore(db,'sqlite')
        exercise(store,seed(store))


def test_http_foreign_profile_no_access(env):
    c=login('client@example.test',env)
    setup(c,env)
    with a.db(True) as db:
        uid=db.execute("SELECT id FROM users WHERE email='client@example.test'").fetchone()['id']
        other=db.execute("SELECT id FROM users WHERE email='other@example.test'").fetchone()['id']
        import planner, engagement
        gid=planner.make_plan(db,other,'career',30,15,engagement.today(a))
        db.execute('UPDATE companion_intakes SET goal_id=? WHERE user_id=?',(gid,uid))
        assert not onboarding.ready(db,uid)
    assert dev(c,'checkin',available=30,worked=0,status='planned',blocker='none').status_code==403
    assert c.get('/development').status_code==200
    assert 'Available minutes' not in c.get('/development').text
