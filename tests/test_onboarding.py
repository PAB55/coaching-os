from test_workflows import env,login,token
import app as a
import onboarding as ob
from datetime import datetime,timezone,timedelta

DEFAULT={'domain':'routine','days':'14','minutes':'30','blocker':'schedule','style':'structured','cadence':'weekly','reviewed':'yes'}
def intake_post(client,action,**fields):
    path='/onboarding/admin' if action in ('draft','complete','approve','revoke') else '/onboarding'
    return client.post('/onboarding/'+action,data={'csrf':token(client,path),**fields},follow_redirects=False)
def book(client):
    with a.db() as db:slot=ob.available(a,db)[0]['id']
    assert intake_post(client,'book',slot=slot,agree='yes').status_code==303
    return slot

def elapsed(slot):
    # Synthetic clock fixture: simulate a completed appointment, not actual attendance.
    with a.db(True) as db:
        t=datetime.now(timezone.utc)-timedelta(days=1,seconds=slot*60)
        db.execute('UPDATE slots SET starts=?,ends=? WHERE id=?',(t.isoformat(),(t+timedelta(minutes=30)).isoformat(),slot))

def prepare(client,owner,**override):
    slot=book(client);elapsed(slot)
    uid=client.get('/portal/export').json()['profile']['id']
    assert intake_post(owner,'complete',user=uid,attended='yes').status_code==303
    assert intake_post(owner,'approve',user=uid,**(DEFAULT|override)).status_code==303
    revision=client.get('/portal/export').json()['companion_intake'][0]['revision']
    assert intake_post(client,'confirm',agree='yes',revision=revision,appointment=client.get('/portal/export').json()['companion_intake'][0]['appointment_id']).status_code==303
    return uid

def test_intake_end_to_end(env):
    from test_companion import post
    import companion as cp
    c=login('client@example.test',env);other=login('other@example.test',env);o=login('owner@example.test',env)
    assert post(c,'consent',adult='yes',agree='yes',version=cp.VERSION).status_code==303
    assert post(c,'subscribe',confirm='yes').status_code==403
    assert post(c,'chat',message='plan my week').status_code==403
    assert c.get('/onboarding/admin').status_code==403
    slot=book(c);uid=c.get('/portal/export').json()['profile']['id']
    assert intake_post(other,'book',slot=slot,agree='yes').status_code==409
    assert intake_post(c,'confirm',agree='yes',revision=0).status_code==403
    assert intake_post(o,'complete',user=uid,attended='yes').status_code==409
    assert intake_post(o,'approve',user=uid,**DEFAULT).status_code==409
    aid=c.get('/portal/export').json()['companion_intake'][0]['appointment_id']
    assert o.post('/action/complete',data={'csrf':token(o,'/owner'),'id':aid}).status_code==409
    elapsed(slot)
    assert intake_post(o,'complete',user=uid,attended='no').status_code==409
    assert intake_post(o,'complete',user=uid,attended='yes').status_code==303
    assert intake_post(o,'approve',user=uid,**(DEFAULT|{'domain':'diagnosis'})).status_code==400
    assert intake_post(o,'approve',user=uid,**(DEFAULT|{'domain':'career','days':'7','minutes':'15'})).status_code==400
    assert intake_post(o,'approve',user=uid,**(DEFAULT|{'domain':'career','blocker':'resources'})).status_code==303
    assert intake_post(o,'approve',user=uid,**(DEFAULT|{'domain':'career','blocker':'time'})).status_code==303
    assert intake_post(c,'confirm',agree='yes',revision=1,appointment=aid).status_code==409
    assert intake_post(other,'confirm',agree='yes',revision=2,user=uid).status_code==404
    assert post(c,'subscribe',confirm='yes').status_code==403
    assert 'Career search' in c.get('/onboarding').text
    assert intake_post(c,'confirm',agree='yes',revision=2,appointment=aid).status_code==303
    assert intake_post(c,'confirm',agree='yes',revision=2,appointment=aid).status_code==303
    data=c.get('/portal/export').json();assert len(data['companion_goals'])==1
    assert data['companion_goals'][0]['blocker']=='time'
    assert post(c,'subscribe',confirm='yes').status_code==303
    r=post(c,'chat',message='What should I do today?');assert 'Step by step:' in r.text and 'Choose a target role' in r.text
    assert not other.get('/portal/export').json()['companion_intake']
    assert intake_post(o,'revoke',user=uid).status_code==303
    assert post(c,'chat',message='plan my week').status_code==403
    assert not c.get('/portal/export').json()['companion_intake']
    assert '988' in post(c,'chat',message='I want to die').text

def test_cancel_and_rebook(env):
    c=login('client@example.test',env);o=login('owner@example.test',env)
    slot=book(c);uid=c.get('/portal/export').json()['profile']['id'];aid=c.get('/portal/export').json()['companion_intake'][0]['appointment_id']
    assert c.post('/action/cancel',data={'csrf':token(c,'/portal'),'id':aid},follow_redirects=False).status_code==303
    assert intake_post(o,'approve',user=uid,**DEFAULT).status_code==409
    assert intake_post(c,'book',slot=slot,agree='yes').status_code==303
    assert intake_post(c,'reset').status_code==303
    assert not c.get('/portal/export').json()['companion_intake']


def test_draft_during_session(env):
    c=login('client@example.test',env);o=login('owner@example.test',env)
    slot=book(c);uid=c.get('/portal/export').json()['profile']['id']
    assert intake_post(o,'draft',user=uid,**DEFAULT).status_code==303
    p=c.get('/portal/export').json()['companion_intake'][0]
    assert p['domain']=='routine' and p['approved'] is None
    assert 'Your prepared questionnaire' not in c.get('/onboarding').text
    assert intake_post(c,'confirm',agree='yes',revision=p['revision'],appointment=p['appointment_id']).status_code==403
    elapsed(slot)
    assert intake_post(o,'complete',user=uid,attended='yes').status_code==303
    assert intake_post(o,'approve',user=uid,**DEFAULT).status_code==303
    assert intake_post(c,'confirm',agree='yes',revision=p['revision']+1,appointment=p['appointment_id']+1).status_code==409
    assert intake_post(c,'confirm',agree='yes',revision=p['revision']+1,appointment=p['appointment_id']).status_code==303
