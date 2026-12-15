from datetime import datetime, timedelta, timezone
import app as a
import availability
import onboarding
import pytest
from test_workflows import env, login, post
from test_onboarding import book


def test_recurring_availability_atomic_dst(env):
    o=login('owner@example.test',env)
    # Use explicit historical synthetic clock to verify the US spring transition.
    with a.db(True) as c:
        now=datetime(2026,2,1,tzinfo=timezone.utc)
        assert availability.add(c,'2026-03-01T09:00','discovery','4',a.TZ,now)==4
        starts=[r[0] for r in c.execute("SELECT starts FROM slots WHERE starts LIKE '2026-03-%' ORDER BY starts")]
        assert starts==['2026-03-01T14:00:00+00:00','2026-03-08T13:00:00+00:00','2026-03-15T13:00:00+00:00','2026-03-22T13:00:00+00:00']
        with pytest.raises(ValueError):availability.add(c,'2026-03-01T02:30','discovery','4',a.TZ,now)
        with pytest.raises(availability.Conflict):availability.add(c,'2026-02-22T09:00','discovery','4',a.TZ,now)
        assert not c.execute("SELECT 1 FROM slots WHERE starts LIKE '2026-02-22%'").fetchone()
    future=(datetime.now(a.TZ)+timedelta(days=30)).replace(hour=9,minute=0,second=0,microsecond=0,tzinfo=None).isoformat(timespec='minutes')
    assert post(o,'slot','/owner?tab=calendar',starts=future,kind='session',weeks='4').status_code==303
    assert post(o,'slot','/owner?tab=calendar',starts=future,kind='session',weeks='4').status_code==409


def test_withdrawn_slot_cannot_be_booked_and_reopens_same_id(env):
    o=login('owner@example.test',env);c=login('client@example.test',env)
    with a.db() as db:slot=dict(onboarding.available(a,db)[0])
    assert post(c,'slot_remove','/portal',id=slot['id']).status_code==403
    assert post(o,'slot_remove','/owner?tab=calendar',id=slot['id']).status_code==303
    with a.db() as db:
        assert slot['id'] not in [s['id'] for s in onboarding.available(a,db)]
        assert slot['id'] not in [s['id'] for s in a.open_slots(db,'discovery')]
    from test_onboarding import intake_post
    assert intake_post(c,'book',slot=slot['id'],agree='yes').status_code==409
    local=datetime.fromisoformat(slot['starts']).astimezone(a.TZ).replace(tzinfo=None).isoformat(timespec='minutes')
    assert post(o,'slot','/owner?tab=calendar',starts=local,kind='discovery',weeks='1').status_code==303
    assert intake_post(c,'book',slot=slot['id'],agree='yes').status_code==303
    assert post(o,'slot_remove','/owner?tab=calendar',id=slot['id']).status_code==409


def test_pending_stripe_hold_hidden_and_cannot_be_removed(env):
    o=login('owner@example.test',env)
    with a.db(True) as db:
        s=onboarding.available(a,db)[0];sid=s['id'];uid=a.scalar(db,"SELECT id FROM users WHERE email='client@example.test'")
        db.execute("INSERT INTO stripe_intake_orders(id,user_id,slot_id,amount,created,expires,status) VALUES('synthetic-hold',?,?,9900,0,9999999999,'pending')",(uid,sid))
        assert sid not in [r['id'] for r in a.open_slots(db,'discovery')]
    assert post(o,'slot_remove','/owner?tab=calendar',id=sid).status_code==409


def test_cancelled_booking_history_preserved_after_withdrawal(env):
    o=login('owner@example.test',env);c=login('client@example.test',env)
    sid=book(c);aid=c.get('/portal/export').json()['companion_intake'][0]['appointment_id']
    assert post(c,'cancel','/portal',id=aid).status_code==303
    assert post(o,'slot_remove','/owner?tab=calendar',id=sid).status_code==303
    with a.db() as db:
        assert a.one(db,'SELECT status FROM appointments WHERE id=?',aid)[0]=='cancelled'
        assert a.one(db,'SELECT closed FROM slots WHERE id=?',sid)[0]==1
