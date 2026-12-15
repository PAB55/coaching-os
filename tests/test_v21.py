import pytest
from fastapi.testclient import TestClient
import app as a,owner_assistant as assistant
from test_workflows import env,login,token

def send(c,action,**fields):
    return c.post('/assistant/'+action,data={'csrf':token(c,'/assistant'),**fields},follow_redirects=False)

def test_owner_assistant_aggregate_scope(env):
    owner=login('owner@example.test',env);client=login('client@example.test',env)
    with a.db(True) as db:
        db.execute("UPDATE leads SET name='SECRET LEAD CONTENT',interest='PRIVATE CLIENT GOAL'")
        db.execute("INSERT INTO tasks(title,lead_id) VALUES('PRIVATE TASK',1)")
        f=assistant.facts(a,db)
        assert f['open_leads']==1 and f['followups']==1
        assert assistant.advise(f,'overview')[0]['topic']=='Operations'
    for topic in assistant.TOPICS:
        r=owner.get('/assistant',params={'topic':topic});assert r.status_code==200
        assert all(x not in r.text for x in ('SECRET LEAD CONTENT','PRIVATE CLIENT GOAL','PRIVATE TASK','lead@example.test','client@example.test'))
    assert owner.get('/assistant?topic=unknown').status_code==400
    assert client.get('/assistant').status_code==403 and TestClient(a.app).get('/assistant').status_code==401
    assert client.post('/assistant/scenario',data={'csrf':token(client,'/portal'),**assistant.DEFAULTS}).status_code==403

def test_preview_save_requires_confirmation_and_never_sends(env):
    o=login('owner@example.test',env)
    with a.db() as db:before=a.scalar(db,'SELECT COUNT(*) FROM outbox')
    for channel in assistant.CHANNELS:
        for topic in assistant.DRAFT_TOPICS:
            d=assistant.draft(topic,channel);assert d['body'] and d['title']
    r=send(o,'preview',topic='career',channel='LinkedIn');assert r.status_code==200 and 'Make your next career step concrete' in r.text
    with a.db() as db:assert a.scalar(db,'SELECT COUNT(*) FROM content_drafts')==0
    assert send(o,'save',topic='career',channel='LinkedIn').status_code==400
    assert send(o,'save',topic='bad',channel='LinkedIn',confirm='yes').status_code==400
    for _ in range(2):assert send(o,'save',topic='career',channel='LinkedIn',confirm='yes').status_code==303
    with a.db() as db:
        assert a.scalar(db,'SELECT COUNT(*) FROM content_drafts')==1
        assert a.scalar(db,'SELECT COUNT(*) FROM campaigns')==0
        assert a.scalar(db,'SELECT COUNT(*) FROM outbox')==before
    assert 'Make your next career step concrete' in o.get('/growth').text
    assert o.post('/assistant/save',data={'csrf':'é','topic':'career','channel':'LinkedIn','confirm':'yes'}).status_code==403
    assert o.post('/assistant/save',data={'csrf':token(o,'/assistant'),'topic':'career','channel':'LinkedIn','confirm':'yes'},headers={'Origin':'https://elsewhere.test'}).status_code==403

def test_scenario_financial_math_and_validation(env):
    o=login('owner@example.test',env)
    s=assistant.scenario(100,2900,500,50000,350,10,9900,2500)
    assert s==dict(recurring=290000,onboarding=99000,revenue=389000,processing=13670,expenses=138670,profit=250330,contribution=2298,breakeven=0)
    assert assistant.scenario(0,2900,500,50000,350,0,0,0)['breakeven']==22
    assert assistant.scenario(10,100,100,0,350,0,0,0)['breakeven'] is None
    assert send(o,'scenario',**assistant.DEFAULTS).status_code==200
    assert '$2,503.30' in send(o,'scenario',**assistant.DEFAULTS).text
    for key,value in [('price','NaN'),('price','0'),('price','1.234'),('fee','100.01'),('fixed','-1'),('subscribers','100001'),('intakes','1e2')]:
        assert send(o,'scenario',**{**assistant.DEFAULTS,key:value}).status_code==400
    with a.db() as db:assert a.scalar(db,'SELECT COUNT(*) FROM content_drafts')==0 and a.scalar(db,'SELECT COUNT(*) FROM companion_charges')==0

def test_aggregate_recommendations_have_evidence_and_limits(env):
    with a.db(True) as db:
        f=assistant.facts(a,db)
        assert f['active']==0 and f['cac'] is None
    for topic in assistant.TOPICS:
        for item in assistant.advise(f,topic):assert item['action'] and item['evidence'] and item['url'].startswith('/')
    f.update(open_leads=0,ending=2,pending_refunds=9900)
    assert 'refunds' in assistant.advise(f,'overview')[0]['action']
    assert 'feedback' in assistant.advise(f,'retention')[0]['action']
    assert 'No recorded open leads' in assistant.advise(f,'growth')[0]['action']
