import re, sys, hmac, hashlib, concurrent.futures
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app as a
import pytest
from fastapi.testclient import TestClient

@pytest.fixture
def env(tmp_path,monkeypatch):
    monkeypatch.setattr(a,'DB',tmp_path/'test.sqlite3');monkeypatch.setattr(a,'MODE','sandbox');creds=a.init(True)
    return creds

def token(c,path='/'):
    r=c.get(path);assert r.status_code==200,r.text
    return re.search(r'name="csrf" value="([^"]+)"',r.text).group(1)
def post(c,action,path='/',**data):return c.post('/action/'+action,data={'csrf':token(c,path),**data},follow_redirects=False)
def login(email,creds):
    c=TestClient(a.app);r=post(c,'login','/login',email=email,password=creds[email]);assert r.status_code==303,r.text;return c

def purchase(c):
    r=post(c,'buy','/portal',id=1);assert r.status_code==303,r.text;url=r.headers['location'];cid=url.split('/')[-1];assert post(c,'pay',url,checkout=cid).status_code==303
    return cid

def accept(c):
    with a.db() as db:r=a.one(db,'SELECT * FROM agreements ORDER BY version DESC LIMIT 1')
    assert post(c,'accept','/portal',version=r['version'],hash=r['hash'],accept='yes').status_code==303

def test_full_workflow(env):
    public=TestClient(a.app);o=login('owner@example.test',env);c=login('client@example.test',env)
    assert post(public,'lead',name='Demo',email='client@example.test',adult='yes',region='NY',interest='Career planning',marketing='yes').status_code==303
    with a.db() as db:
        lead=a.one(db,"SELECT id FROM leads WHERE email='client@example.test'")[0];slot=a.open_slots(db,'discovery')[0]['id']
    assert post(o,'discovery','/owner',lead=lead,slot=slot).status_code==303
    with a.db() as db:aid=a.one(db,'SELECT id FROM appointments WHERE lead_id=?',lead)[0]
    assert post(o,'complete','/owner',id=aid).status_code==303
    cid=purchase(c);assert post(c,'pay','/checkout/'+cid,checkout=cid).status_code==303
    with a.db() as db:
        assert a.scalar(db,'SELECT COUNT(*) FROM purchases')==1
        pid=a.one(db,'SELECT id FROM purchases')[0];slot=a.open_slots(db,'session')[0]['id'];assert a.balance(db,pid)==4
    assert post(c,'book','/portal',slot=slot,purchase=pid).status_code==403
    accept(c);assert post(c,'book','/portal',slot=slot,purchase=pid).status_code==303
    with a.db() as db:
        aid=a.one(db,'SELECT id FROM appointments WHERE purchase_id=?',pid)[0];assert a.balance(db,pid)==3
    assert c.get('/portal/calendar/'+str(aid)).status_code==200
    assert post(c,'book','/portal',slot=slot,purchase=pid).status_code==409
    assert post(c,'cancel','/portal',id=aid).status_code==303
    with a.db() as db:assert a.balance(db,pid)==4
    assert post(c,'book','/portal',slot=slot,purchase=pid).status_code==303
    with a.db() as db:aid=a.one(db,"SELECT id FROM appointments WHERE purchase_id=? AND status='booked'",pid)[0]
    assert post(o,'complete','/owner',id=aid).status_code==303
    assert post(o,'expense','/owner',category='Demo software',amount='20.00',day='2026-12-15').status_code==303
    assert post(c,'task_add','/portal',title='Update project checklist').status_code==303
    assert post(o,'queue_marketing','/owner').status_code==303
    assert post(c,'optout','/portal').status_code==303
    assert post(o,'run_jobs','/owner').status_code==303
    assert post(c,'privacy','/portal',kind='export').status_code==303
    with a.db() as db:
        assert a.metrics(db)['net']==43000;assert a.balance(db,pid)==3
        assert a.scalar(db,"SELECT COUNT(*) FROM outbox WHERE recipient='client@example.test' AND marketing=1 AND status='suppressed'")==1
        assert a.scalar(db,'SELECT COUNT(*) FROM privacy')==1
    assert post(o,'refund','/owner',id=pid).status_code==303
    with a.db() as db:assert a.metrics(db)['net']==-2000;assert a.balance(db,pid)==0
    for tab in ['overview','leads','calendar','clients','programs','resources','finance','automation','settings']:
        r=o.get('/owner?tab='+tab);assert r.status_code==200,(tab,r.text)
    assert c.get('/portal').status_code==200

def test_access_and_csrf(env):
    c=login('client@example.test',env);other=login('other@example.test',env);o=login('owner@example.test',env);anon=TestClient(a.app)
    assert anon.get('/owner').status_code==401;assert c.get('/owner').status_code==403;assert c.get('/owner/export').status_code==403;assert o.get('/portal').status_code==403
    assert c.post('/action/buy',data={'id':1}).status_code==403
    cid=purchase(c);accept(c);accept(other)
    with a.db() as db:pid=a.one(db,'SELECT id FROM purchases')[0];slot=a.open_slots(db,'session')[0]['id']
    assert other.get('/checkout/'+cid).status_code==404
    assert post(other,'pay','/portal',checkout=cid).status_code==404
    assert post(other,'book','/portal',slot=slot,purchase=pid).status_code==403
    assert post(c,'book','/portal',slot=slot,purchase=pid).status_code==303
    with a.db() as db:aid=a.one(db,'SELECT id FROM appointments')[0]
    assert post(other,'cancel','/portal',id=aid).status_code==404
    assert other.get('/portal/calendar/'+str(aid)).status_code==404
    assert post(c,'refund','/portal',id=pid).status_code==403
    assert post(anon,'lead',name='No',email='real@example.com',adult='yes',region='NY',interest='Career planning').status_code==400

def test_version_region_and_signature(env,monkeypatch):
    c=login('client@example.test',env);o=login('owner@example.test',env)
    r=post(c,'buy','/portal',id=1);url=r.headers['location'];cid=url.split('/')[-1]
    with pytest.raises(Exception) as ex:
        with a.db(True) as db:a.payment_event(db,cid,'wrong')
    assert ex.value.status_code==403
    assert post(o,'program_edit','/owner',id=1,name='Revised demo',description='New text',price='500',credits=4,cadence='monthly',active='yes').status_code==303
    assert post(c,'pay',url,checkout=cid).status_code==403
    with a.db(True) as db:db.execute("UPDATE users SET region='CA' WHERE email='client@example.test'")
    assert post(c,'buy','/portal',id=1).status_code==403
    monkeypatch.setattr(a,'MODE','production');assert c.get('/').status_code==503;assert c.post('/action/pay').status_code==503

def test_concurrent_booking(env):
    c=login('client@example.test',env);purchase(c);accept(c)
    with a.db() as db:pid=a.one(db,'SELECT id FROM purchases')[0];slot=a.open_slots(db,'session')[0]['id'];u=a.one(db,"SELECT * FROM users WHERE email='client@example.test'")
    def attempt(_):
        try:
            with a.db(True) as db:a.book(db,slot,u=u,purchase=pid)
            return 200
        except Exception as ex:return ex.status_code
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:assert sorted(pool.map(attempt,range(2)))==[200,409]
    with a.db() as db:assert a.balance(db,pid)==3

def test_new_agreement_relocks(env):
    c=login('client@example.test',env);o=login('owner@example.test',env);purchase(c);accept(c)
    assert post(o,'agreement','/owner',body='New synthetic agreement.').status_code==303
    with a.db() as db:pid=a.one(db,'SELECT id FROM purchases')[0];slot=a.open_slots(db,'session')[0]['id']
    assert post(c,'book','/portal',slot=slot,purchase=pid).status_code==403
    assert 'Review needed' in c.get('/portal').text

def test_simulated_subscription_lifecycle(env):
    c=login('client@example.test',env);o=login('owner@example.test',env);other=login('other@example.test',env);purchase(c)
    with a.db() as db:sid=a.one(db,'SELECT id FROM subscriptions')[0];assert a.metrics(db)['mrr']==45000
    assert post(other,'subscription_cancel','/portal',id=sid).status_code==404
    assert post(o,'renew_fail','/owner',id=sid,cycle=1).status_code==303
    with a.db() as db:assert a.metrics(db)['mrr']==0;assert a.scalar(db,'SELECT COUNT(*) FROM purchases')==1
    assert post(o,'renew','/owner',id=sid,cycle=1).status_code==303
    assert post(o,'renew','/owner',id=sid,cycle=1).status_code==409
    with a.db() as db:assert a.metrics(db)['gross']==90000;assert a.metrics(db)['mrr']==45000;assert a.scalar(db,'SELECT COUNT(*) FROM purchases')==2
    assert post(c,'subscription_cancel','/portal',id=sid).status_code==303
    assert post(o,'renew','/owner',id=sid,cycle=2).status_code==409
    with a.db() as db:assert a.metrics(db)['mrr']==0
