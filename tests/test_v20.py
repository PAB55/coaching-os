import time,csv,io
from datetime import datetime,timezone,timedelta
from fastapi.testclient import TestClient
import app as a,analytics
from test_workflows import env,login,purchase,post as workflow
from test_companion import setup,post


def test_aggregate_ledger_and_export(env):
    o=login('owner@example.test',env);c=login('client@example.test',env);setup(c,env);purchase(c)
    day=datetime.now(timezone.utc).date();today=day.isoformat()
    with a.db(True) as db:
        uid=a.scalar(db,"SELECT id FROM users WHERE email='client@example.test'")
        db.execute("UPDATE purchases SET status='refunded'")
        db.execute('INSERT INTO expenses(category,amount,day) VALUES(?,?,?)',('Marketing',6000,today))
        db.execute('INSERT INTO expenses(category,amount,day) VALUES(?,?,?)',('Software',1000,today))
        db.execute('INSERT INTO expenses(category,amount,day) VALUES(?,?,?)',('Marketing',9000,(day+timedelta(days=1)).isoformat()))
        r=analytics.report(a,db)
        assert r['rows'][0]['gross']==45000 and r['rows'][0]['refund']==45000
        assert r['rows'][2]['net']==2900
        assert r['net']==sum(x['net'] for x in r['rows']) and r['operating_result']==r['net']-7000
        assert r['future_expenses']==9000 and r['new']==1 and r['cac']==6000
        assert r['current']['simulator']=={'active':1,'renewing':1,'renewing_value':2900,'ending':0}
    page=o.get('/analytics');assert page.status_code==200 and 'Business intelligence' in page.text and 'client@example.test' not in page.text
    result=o.get('/analytics/export');assert result.status_code==200 and 'attachment' in result.headers['content-disposition']
    rows=list(csv.DictReader(io.StringIO(result.text)));assert any(x['metric']=='cac' and x['value']=='6000' for x in rows)
    assert 'client@example.test' not in result.text
    for path in ['/analytics','/analytics/export']:
        assert c.get(path).status_code==403 and TestClient(a.app).get(path).status_code==401


def test_cohort_cancellation_and_expiry(env):
    c=login('client@example.test',env);setup(c,env)
    assert post(c,'cancel').status_code==303
    with a.db(True) as db:
        r=analytics.report(a,db);assert r['current']['simulator']['ending']==1 and r['current']['simulator']['renewing_value']==0
        assert r['cohorts'][0]['currently_entitled']==1 and r['cac'] is None
        db.execute('UPDATE companion_memberships SET period_end=0')
        r=analytics.report(a,db);assert r['cohorts'][0]['activated']==1 and r['cohorts'][0]['currently_entitled']==0 and r['total_entitled']==0
        assert r['new']==1


def test_separate_provider_records_and_gapped_history(env):
    with a.db(True) as db:
        uid=a.scalar(db,"SELECT id FROM users WHERE email='client@example.test'");slot=a.scalar(db,'SELECT MIN(id) FROM slots');now=int(time.time());today=datetime.now(timezone.utc).date()
        for i,status,pi in [(1,'booked','pi_1'),(2,'refund_due','pi_2'),(3,'refunded','pi_3'),(4,'pending',None)]:
            db.execute('INSERT INTO stripe_intake_orders(id,user_id,slot_id,amount,created,expires,status,payment_intent) VALUES(?,?,?,?,?,?,?,?)',(str(i),uid,slot,9900,now,now+60,status,pi))
        db.execute("INSERT INTO stripe_membership_orders(id,user_id,amount,created,expires,appointment_id,revision,status) VALUES('order',?,?,?,?,?,?,'active')",(uid,2900,now,now+60,1,1))
        for i,valid in [(1,1),(2,0)]:db.execute('INSERT INTO stripe_membership_invoices VALUES(?,?,?,?,?,?,?)',(str(i),'order',2900,now-30,now+30,now,valid))
        for offset,n in [(4,0),(1,1),(0,2)]:db.execute('INSERT INTO subscriber_snapshots VALUES(?,?,?,?,?)',((today-timedelta(days=offset)).isoformat(),now,3,2,n))
        r=analytics.report(a,db);assert r['test']==dict(intake=29700,refund=9900,pending=9900,valid_invoices=2900,invalid_invoices=2900)
        assert r['net']==0 and r['total_entitled']==0 and r['new']==0 and r['cac'] is None
        assert [x['change'] for x in r['history']]==[1,None,None]
