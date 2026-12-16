"""Owner overview displays actual simulated digital revenue without mixing Stripe test records."""
from test_workflows import env,login
from test_companion import setup
import app as a


def test_owner_digital_summary(env,monkeypatch):
    monkeypatch.setenv('ONBOARDING_DEMO_FEE_CENTS','0')
    c=login('client@example.test',env);o=login('owner@example.test',env);setup(c,env)
    with a.db(True) as d:
        p=a.one(d,'SELECT user_id,appointment_id FROM companion_intakes')
        d.execute('INSERT INTO companion_intake_payments(appointment_id,user_id,amount,created) VALUES(?,?,9900,1)',(p['appointment_id'],p['user_id']))
    r=o.get('/owner');assert r.status_code==200
    assert 'Digital membership &amp; intake' in r.text and '$99.00' in r.text and '$29.00' in r.text
    assert 'Active companion members · simulator' in r.text
    assert c.get('/owner').status_code==403
