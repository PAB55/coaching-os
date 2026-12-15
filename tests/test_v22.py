from datetime import datetime,timezone,timedelta
import app as a, growth_queue as g
from test_workflows import env,login,token

def age(c):
    c.execute("UPDATE lead_events SET created=datetime('now','-3 days')")

def test_review_queue_confirm_idempotent_and_no_delivery(env):
    owner=login('owner@example.test',env)
    with a.db(True) as c:
        age(c); view=g.preview(c); assert len(view['rows'])==1
        before=a.scalar(c,'SELECT COUNT(*) FROM outbox')
    csrf=token(owner,'/growth')
    assert 'Create 1 review tasks' in owner.get('/growth').text
    fields={'csrf':csrf,'revision':view['revision'],'confirm':'yes'}
    assert owner.post('/business/review_queue',data={**fields,'confirm':'no'}).status_code==400
    assert owner.post('/business/review_queue',data=fields,follow_redirects=False).status_code==303
    assert owner.post('/business/review_queue',data=fields).status_code==409
    with a.db(True) as c:
        assert a.scalar(c,'SELECT COUNT(*) FROM growth_review_tasks')==1
        assert a.scalar(c,'SELECT COUNT(*) FROM outbox')==before
        assert a.scalar(c,'SELECT COUNT(*) FROM campaigns')==0
        import business
        c.execute("UPDATE leads SET created=datetime('now','-3 days')")
        business.process(a,c)
        assert a.scalar(c,'SELECT COUNT(*) FROM tasks WHERE lead_id=1')==1
        c.execute('UPDATE tasks SET done=1')
        assert not g.preview(c)['rows']
        c.execute("UPDATE leads SET stage='contacted'");age(c)
        assert len(g.preview(c)['rows'])==1

def test_queue_stale_consent_and_role(env):
    owner=login('owner@example.test',env);client=login('client@example.test',env)
    with a.db(True) as c:
        age(c);view=g.preview(c);assert view['rows']
        c.execute("INSERT INTO suppression(email) VALUES('lead@example.test')")
    fields={'csrf':token(owner,'/growth'),'revision':view['revision'],'confirm':'yes'}
    assert owner.post('/business/review_queue',data=fields).status_code==409
    assert client.post('/business/review_queue',data={**fields,'csrf':token(client,'/portal')}).status_code==403
    assert client.get('/growth').status_code==403
    with a.db(True) as c:
        assert not g.preview(c)['rows']
        c.execute('DELETE FROM suppression');c.execute("UPDATE leads SET stage='converted'");age(c)
        assert not g.preview(c)['rows']
        assert a.scalar(c,'SELECT COUNT(*) FROM growth_review_tasks')==0

def test_queue_current_stage_age_and_open_task(env):
    with a.db(True) as c:
        age(c);c.execute("UPDATE leads SET stage='contacted'");assert not g.preview(c)['rows']
        age(c);c.execute("INSERT INTO tasks(lead_id,title) VALUES(1,'Existing task')");assert not g.preview(c)['rows']
        c.execute('UPDATE tasks SET done=1');assert len(g.preview(c)['rows'])==1
        c.execute('UPDATE leads SET marketing=0');assert not g.preview(c)['rows']
