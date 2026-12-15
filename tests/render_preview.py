"""Offline browser render of real server responses. Not a live browser navigation test.
Usage: python tests/render_preview.py /path/to/output (requires Playwright + Chromium).
"""
import re, sys, tempfile, os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

def post(c,action,path,**data):
    r=c.get(path);csrf=re.search(r'name="csrf" value="([^"]+)"',r.text).group(1)
    return c.post('/action/'+action,data={'csrf':csrf,**data},follow_redirects=False)

def render(html):
    # Embed only our static assets in the test document; no network requests.
    html=html.replace('<link rel="stylesheet" href="/static/style.css">','<style>'+ (app.ROOT/'static/style.css').read_text()+'</style>')
    html=html.replace('<script defer src="/static/app.js"></script>','')
    return html.replace('</body>','<script>'+(app.ROOT/'static/app.js').read_text()+'</script></body>')

def main():
    out=Path(sys.argv[1] if len(sys.argv)>1 else 'previews');out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        app.DB=Path(d)/'browser.sqlite3';creds=app.init(True)
        o=TestClient(app.app);c=TestClient(app.app);anon=TestClient(app.app)
        for client,e in [(o,'owner@example.test'),(c,'client@example.test')]:
            assert post(client,'login','/login',email=e,password=creds[e]).status_code==303
        r=post(c,'buy','/portal',id=1);url=r.headers['location'];assert post(c,'pay',url,checkout=url.split('/')[-1]).status_code==303
        with app.db() as db:
            agreement=app.one(db,'SELECT * FROM agreements ORDER BY version DESC LIMIT 1');slot=app.open_slots(db,'session')[0]['id'];pid=app.one(db,'SELECT id FROM purchases')[0]
        assert post(c,'accept','/portal',version=agreement['version'],hash=agreement['hash'],accept='yes').status_code==303
        assert post(c,'book','/portal',slot=slot,purchase=pid).status_code==303
        assert post(o,'expense','/owner',category='Demo software',amount='20',day='2026-12-15').status_code==303
        import companion
        def cp(action,**data):
            csrf=re.search(r'name="csrf" value="([^"]+)"',c.get('/companion').text).group(1)
            return c.post('/companion/'+action,data={'csrf':csrf,**data},follow_redirects=False)
        assert cp('consent',adult='yes',agree='yes',version=companion.VERSION).status_code==303
        sys.path.insert(0,str(app.ROOT/'tests'))
        from test_onboarding import prepare, book
        other=TestClient(app.app)
        assert post(other,'login','/login',email='other@example.test',password=creds['other@example.test']).status_code==303
        book(other)
        prepare(c,o)
        assert cp('subscribe',confirm='yes').status_code==303
        assert cp('preferences',tone='warm',detail='expanded',format='checklist',accountability='autonomy').status_code==303
        assert cp('goal_create',domain='career',days='14',minutes='30').status_code==303
        gid=c.get('/portal/export').json()['companion_goals'][0]['id']
        assert cp('goal_step',goal=gid,ordinal='0',done='1').status_code==303
        from test_engagement import post as devpost
        assert devpost(o,'publish',course='weekly-v1',enabled=1,reviewed='yes').status_code==303
        assert devpost(c,'enroll',course='weekly-v1').status_code==303
        assert devpost(c,'lesson',course='weekly-v1',lesson=0,done=1).status_code==303
        assert devpost(c,'checkin',available=15,worked=20,status='worked',blocker='time').status_code==303
        with sync_playwright() as p:
            executable=os.getenv('CHROMIUM_PATH','/usr/bin/chromium');browser=p.chromium.launch(executable_path=executable,args=['--no-sandbox']);errors=[]
            for name,client,path,width in [('home',anon,'/',1440),('owner',o,'/owner',1440),('finance',o,'/owner?tab=finance',390),('client',c,'/portal',390),('digital',anon,'/digital',1440),('companion',c,'/companion',390),('companion-admin',o,'/companion/admin',1440),('onboarding',c,'/onboarding',390),('onboarding-admin',o,'/onboarding/admin',1440),('development',c,'/development',390),('development-admin',o,'/development/admin',1440),('stripe-test-orders',o,'/stripe-intake',1440),('stripe-test-memberships',o,'/stripe-membership',390)]:
                resp=client.get(path);assert resp.status_code==200
                page=browser.new_page(viewport={'width':width,'height':900});page.on('pageerror',lambda e:errors.append(str(e)));page.set_content(render(resp.text));assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),name
                if name=='finance':
                    page.locator('#calc-clients').fill('25');assert page.locator('#calc-revenue').inner_text()=='$195,000';assert page.locator('#calc-profit').inner_text()=='$167,700'
                if name=='client':assert page.get_by_role('link',name='Calendar file').is_visible()
                page.screenshot(path=str(out/(name+'.png')),full_page=True);page.close()
            resp=cp('chat',goal=gid,message='I only have 5 minutes today');assert resp.status_code==200 and 'That gives us 5 minute(s)' in resp.text
            page=browser.new_page(viewport={'width':390,'height':900});page.on('pageerror',lambda e:errors.append(str(e)));page.set_content(render(resp.text));assert page.evaluate('document.documentElement.scrollWidth <= innerWidth');assert page.locator('.companion-reply').is_visible();page.screenshot(path=str(out/'companion-conversation.png'),full_page=True);page.close()
            resp=cp('chat',goal=gid,message='Give me an example');assert resp.status_code==200 and 'Sure' in resp.text
            page=browser.new_page(viewport={'width':390,'height':900});page.on('pageerror',lambda e:errors.append(str(e)));page.set_content(render(resp.text));assert page.evaluate('document.documentElement.scrollWidth <= innerWidth');assert page.locator('.companion-reply').is_visible();assert page.get_by_text('Currently used: Warm and encouraging').count()==1;page.screenshot(path=str(out/'personalization.png'),full_page=True);page.close()
            assert cp('bookmark_save',goal=gid,focus='progress',agree='yes').status_code==303
            resp=cp('chat',goal=gid,message='Resume my saved focus');assert resp.status_code==200 and 'You saved this focus: Review progress' in resp.text
            page=browser.new_page(viewport={'width':390,'height':900});page.on('pageerror',lambda e:errors.append(str(e)));page.set_content(render(resp.text));assert page.evaluate('document.documentElement.scrollWidth <= innerWidth');assert page.get_by_role('button',name='Resume',exact=True).is_visible();page.screenshot(path=str(out/'saved-focus.png'),full_page=True);page.close()
            assert not errors,errors;browser.close()
    print('PASS: offline Chromium render, 16 pages, mobile overflow checks, calculator interaction; live browser navigation not tested.')
if __name__=='__main__':main()
