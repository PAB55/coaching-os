import app as a
from test_workflows import env,login,token
from test_companion import setup
from test_engagement import post as dev

def submit(c,action,**f):
    return c.post('/courses/builder/'+action,data={'csrf':token(c,'/courses/builder' if c.get('/courses/builder').status_code==200 else '/portal'),**f},follow_redirects=False)

def test_versioned_curriculum_lifecycle(env):
    o=login('owner@example.test',env);c=login('client@example.test',env);setup(c,env)
    assert c.get('/courses/builder').status_code==403
    fields=dict(title='Project practice',lesson0='Choose work',body0='Choose an output.',exercise0='Write a checklist.')
    assert submit(c,'save',**fields).status_code==403
    assert submit(o,'save',title='Incomplete').status_code==400
    r=submit(o,'save',**fields);assert r.status_code==303;key=r.headers['location'].split('=')[1]
    assert 'Write a checklist.' in o.get(r.headers['location']).text
    assert 'Project practice' not in c.get('/development').text
    assert submit(o,'publish',draft=key,revision=1).status_code==400
    assert submit(o,'save',draft=key,revision=1,**fields).status_code==303
    assert submit(o,'publish',draft=key,revision=1,reviewed='yes').status_code==409
    assert submit(o,'publish',draft=key,revision=2,reviewed='yes').status_code==303
    v1=f'custom-{key}-v1'
    assert dev(c,'enroll',course=v1).status_code==404
    assert dev(o,'publish',course=v1,enabled=1,reviewed='yes').status_code==303
    assert dev(c,'enroll',course=v1).status_code==303
    assert dev(c,'lesson',course=v1,lesson=0,done=1).status_code==303
    r=submit(o,'revise',course=v1);assert r.status_code==303;key2=r.headers['location'].split('=')[1]
    assert submit(o,'save',draft=key2,revision=1,**{**fields,'exercise0':'Write a revised checklist.'}).status_code==303
    assert submit(o,'publish',draft=key2,revision=2,reviewed='yes').status_code==303
    v2=f'custom-{key}-v2'
    assert dev(o,'publish',course=v2,enabled=1,reviewed='yes').status_code==303
    assert dev(c,'enroll',course=v2).status_code==303
    page=c.get('/development').text;assert 'Write a checklist.' in page and 'Write a revised checklist.' in page
    assert dev(c,'enroll',course=v2).status_code==303
    assert c.get('/portal/export').json()['companion_lessons']==[{'course':v1,'lesson':0}]
    assert dev(o,'publish',course=v1,enabled=0).status_code==303
    assert dev(c,'lesson',course=v1,lesson=0,done=0).status_code==404
    assert 'Write a checklist.' not in c.get('/development').text
    assert submit(o,'publish',draft=key2,revision=2,reviewed='yes').status_code==404

def test_draft_escaping_and_deletion(env):
    o=login('owner@example.test',env)
    assert submit(o,'save',title='X',lesson0='A',body0='B',exercise0='C',lesson1='incomplete').status_code==400
    r=submit(o,'save',title='<script>alert(1)</script>',lesson0='A',body0='B',exercise0='C');assert r.status_code==303
    assert '&lt;script&gt;' in o.get(r.headers['location']).text
    key=r.headers['location'].split('=')[1]
    assert submit(o,'delete',draft=key,revision=1).status_code==303
    assert o.get(r.headers['location']).status_code==404

def test_mobile_manifest_no_private_cache(env):
    from fastapi.testclient import TestClient
    anon=TestClient(a.app);c=login('client@example.test',env);o=login('owner@example.test',env)
    m=anon.get('/static/manifest.webmanifest');assert m.status_code==200
    assert m.json()['start_url']=='/' and m.json()['display']=='standalone'
    for icon in m.json()['icons']:assert anon.get(icon['src']).status_code==200
    page=c.get('/portal');assert 'aria-label="Client shortcuts"' in page.text
    assert page.headers['cache-control']=='no-store'
    assert 'aria-label="Client shortcuts"' not in o.get('/owner').text
    assert 'serviceWorker' not in (a.ROOT/'static/app.js').read_text()
