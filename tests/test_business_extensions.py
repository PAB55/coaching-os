from test_workflows import env,login,token
import app as a
from fastapi.testclient import TestClient

def post(c,action,path='/growth',**fields):return c.post('/business/'+action,data={'csrf':token(c,path),**fields},follow_redirects=False)
def test_campaign_consent_and_export(env):
    o=login('owner@example.test',env);c=login('client@example.test',env)
    assert c.get('/growth').status_code==403
    assert post(o,'campaign_create',title='Synthetic newsletter',body='Project planning tips',source='All',stage='All').status_code==303
    with a.db() as db:cid=a.scalar(db,'SELECT id FROM campaigns')
    assert post(o,'campaign_queue',id=cid).status_code==409
    assert post(o,'campaign_approve',id=cid).status_code==303
    assert post(o,'campaign_queue',id=cid).status_code==303
    assert post(o,'campaign_queue',id=cid).status_code==409
    with a.db() as db:assert a.scalar(db,'SELECT COUNT(*) FROM campaign_targets')==1
    assert post(o,'campaign_cancel',id=cid).status_code==303
    with a.db() as db:assert a.scalar(db,"SELECT COUNT(*) FROM outbox WHERE kind='campaign' AND status='suppressed'")==1
    assert c.get('/portal/export').json()['profile']['email']=='client@example.test'
    assert 'password' not in c.get('/portal/export').json()['profile']
