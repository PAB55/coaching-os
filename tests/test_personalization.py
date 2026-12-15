import app as a
import intelligence as ai
import companion as cp
import personalization as p
from test_workflows import env,login
from test_companion import post,setup
from test_onboarding import book,elapsed,intake_post,DEFAULT
from test_intelligence import config

PREFS={'tone':'warm','detail':'expanded','format':'checklist','accountability':'autonomy'}

def test_intake_preferences_confirmation_and_validation(env):
    c=login('client@example.test',env);o=login('owner@example.test',env);other=login('other@example.test',env)
    slot=book(c);elapsed(slot);uid=c.get('/portal/export').json()['profile']['id']
    assert intake_post(o,'complete',user=uid,attended='yes').status_code==303
    assert intake_post(o,'approve',user=uid,**(DEFAULT|PREFS|{'tone':'diagnosis'})).status_code==400
    assert intake_post(o,'approve',user=uid,**(DEFAULT|PREFS)).status_code==303
    i=c.get('/portal/export').json()['companion_intake'][0]
    assert all(i[k]==v for k,v in PREFS.items())
    assert 'Warm and encouraging' in c.get('/onboarding').text
    assert 'Worked examples' in o.get('/onboarding/admin').text
    assert not other.get('/portal/export').json()['companion_intake']
    assert intake_post(c,'confirm',agree='yes',revision=i['revision'],appointment=i['appointment_id']).status_code==303
    assert post(c,'consent',adult='yes',agree='yes',version=cp.VERSION).status_code==303
    assert post(c,'subscribe',confirm='yes').status_code==303
    r=post(c,'chat',message='Give me an example')
    assert 'Sure' in r.text and 'Choose one recurring activity and what counts as done' in r.text and 'Choose whether this fits' in r.text

def test_private_preference_lifecycle(env):
    c=login('client@example.test',env);o=login('owner@example.test',env);other=login('other@example.test',env)
    assert post(c,'preferences',**PREFS).status_code==403
    setup(c,env)
    assert post(c,'preferences',**(PREFS|{'detail':'secret'})).status_code==400
    assert post(c,'preferences',**PREFS).status_code==303
    assert c.get('/portal/export').json()['companion_preferences']==[PREFS]
    assert not other.get('/portal/export').json()['companion_preferences']
    assert 'Currently used: Warm and encouraging' in c.get('/companion').text
    assert 'Currently used: Warm and encouraging' not in o.get('/onboarding/admin').text
    assert post(c,'preferences_clear').status_code==303
    assert not c.get('/portal/export').json()['companion_preferences']
    assert post(c,'preferences',**PREFS).status_code==303
    assert post(c,'withdraw').status_code==303
    assert not c.get('/portal/export').json()['companion_preferences']

def test_provider_context_and_inflight_preferences(env,monkeypatch):
    config(monkeypatch);c=login('client@example.test',env);setup(c,env)
    assert post(c,'preferences',**PREFS).status_code==303
    calls=[]
    def generate(text,ctx):
        calls.append(ctx)
        return 'ok','Try one concrete planning example.'
    monkeypatch.setattr(ai,'generate',generate)
    assert 'Try one concrete planning example' in post(c,'chat',message='project example',generate='yes').text
    assert calls[0]['preferences']==PREFS
    def stale(text,ctx):
        with a.db(True) as db:
            uid=a.scalar(db,"SELECT id FROM users WHERE email='client@example.test'")
            p.save(db,uid,PREFS|{'tone':'direct'})
        return 'ok','This stale reply should be discarded.'
    monkeypatch.setattr(ai,'generate',stale)
    r=post(c,'chat',message='project example',generate='yes')
    assert r.status_code==409 and 'This stale reply' not in r.text
