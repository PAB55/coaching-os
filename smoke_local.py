"""Disposable, credential-free local HTTP smoke test. Does not use the real database."""
import os
import re
import socket
import sqlite3
from datetime import datetime, timedelta, timezone
import subprocess
import sys
import tempfile
import time
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parent


def run(browser=False):
    with tempfile.TemporaryDirectory(prefix='coaching-smoke-') as tmp:
        db = Path(tmp) / 'smoke.sqlite3'
        # Do not inherit any provider or customer configuration.
        env = {k: v for k, v in os.environ.items() if not k.startswith(('STRIPE_', 'COMPANION_', 'EMAIL_', 'RESEND_', 'ONBOARDING_'))}
        env.update(APP_ENV='sandbox', COACH_DB=str(db))
        init = subprocess.run([sys.executable, 'app.py', 'init'], cwd=ROOT, env=env, capture_output=True, text=True, check=True)
        creds = dict(re.findall(r'^(\S+@example\.test)  (\S+)$', init.stdout, re.M))
        assert 'owner@example.test' in creds and 'client@example.test' in creds
        subprocess.run([sys.executable, 'release_check.py', '--database', str(db)], cwd=ROOT, env=env, check=True)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        proc = subprocess.Popen([sys.executable, 'app.py', 'run', '--port', str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            base = f'http://127.0.0.1:{port}'
            with httpx.Client(base_url=base, trust_env=False, timeout=3) as c:
                for _ in range(40):
                    if proc.poll() is not None: raise RuntimeError('Sandbox server exited before health check.')
                    try:
                        response = c.get('/health')
                        if response.status_code == 200: break
                    except httpx.TransportError: pass
                    time.sleep(.2)
                else: raise RuntimeError('Loopback health check did not respond.')
                assert response.json() == {'status':'ok','mode':'sandbox','live':False}
                assert c.get('/owner').status_code == 401
                assert c.get('/health', headers={'Host':'example.com'}).status_code == 403
                for role, page in [('owner', '/owner'), ('client','/portal')]:
                    c.cookies.clear()
                    login = c.get('/login'); assert login.status_code == 200
                    csrf = re.search(r'name="csrf" value="([^"]+)"', login.text).group(1)
                    address = role+'@example.test'
                    result = c.post('/action/login', data={'email':address,'password':creds[address],'csrf':csrf})
                    assert result.status_code == 303 and result.headers['location'] == page
                    assert c.get(page).status_code == 200
                    assert c.get('/portal' if role=='owner' else '/owner').status_code == 403
                    for path in ('/analytics','/analytics/export','/assistant','/growth'):
                        report = c.get(path)
                        assert report.status_code == (200 if role=='owner' else 403)
                        if role=='owner':
                            assert ({'/analytics':'Business intelligence','/analytics/export':'section,metric,value,unit','/assistant':'Your business assistant','/growth':'Follow-up review queue'}[path]) in report.text
                    if role=='owner':
                        csrf = re.search(r'name="csrf" value="([^"]+)"', c.get('/assistant').text).group(1)
                        preview = c.post('/assistant/preview', data={'csrf':csrf,'topic':'career','channel':'LinkedIn'})
                        assert preview.status_code == 200 and 'Save to growth studio' in preview.text
                        scenario = c.post('/assistant/scenario', data={'csrf':csrf,'subscribers':'100','price':'29','variable':'5','fixed':'500','fee':'3.5','intakes':'10','intake_price':'99','intake_cost':'25'})
                        assert scenario.status_code == 200 and '$2,503.30' in scenario.text
                print('PASS: real loopback HTTP health, authentication, role isolation, owner analytics, CSV, assistant preview and scenario, growth review page, and host rejection.')
            customer_journey(base, creds, db)
            if browser:
                browser_smoke(base, creds)
        finally:
            proc.terminate()
            try: proc.wait(timeout=5)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait()


def customer_journey(base, creds, database):
    """Real HTTP requests against this script's disposable database only.

    The single direct database update represents elapsed appointment time, not
    actual attendance. Every other transition uses authenticated HTTP routes.
    """
    def form(c, path, source, expected=303, **data):
        page=c.get(source)
        assert page.status_code==200, (source,page.status_code)
        csrf=re.search(r'name="csrf" value="([^"]+)"',page.text).group(1)
        response=c.post(path,data={'csrf':csrf,**data},follow_redirects=False)
        assert response.status_code==expected,(path,response.status_code,expected)
        return response
    with httpx.Client(base_url=base,trust_env=False,timeout=5) as owner, httpx.Client(base_url=base,trust_env=False,timeout=5) as client:
        form(owner,'/action/login','/login',email='owner@example.test',password=creds['owner@example.test'])
        form(client,'/digital/signup','/digital',email='journey@example.test',password='synthetic-demo-password-24',adult='yes',region='NY',demo='yes')
        form(client,'/companion/chat','/companion',403,message='What should I do today?')
        with sqlite3.connect(database) as c:
            sid=c.execute("SELECT id FROM slots WHERE kind='discovery' ORDER BY starts LIMIT 1").fetchone()[0]
        form(client,'/onboarding/book','/onboarding',slot=sid,agree='yes')
        data=client.get('/portal/export').json();uid=data['profile']['id'];aid=data['companion_intake'][0]['appointment_id']
        form(owner,'/onboarding/complete','/onboarding/admin',409,user=uid,attended='yes')
        # Simulated elapsed appointment time, exclusively in the temporary DB.
        past=datetime.now(timezone.utc)-timedelta(days=1)
        with sqlite3.connect(database) as c:
            c.execute('UPDATE slots SET starts=?,ends=? WHERE id=?',(past.isoformat(),(past+timedelta(minutes=30)).isoformat(),sid))
        form(owner,'/onboarding/complete','/onboarding/admin',user=uid,attended='yes')
        form(owner,'/onboarding/approve','/onboarding/admin',user=uid,reviewed='yes',domain='career',days='14',minutes='30',blocker='time',style='structured',cadence='weekly')
        profile=client.get('/portal/export').json()['companion_intake'][0]
        form(client,'/onboarding/confirm','/onboarding',agree='yes',revision=profile['revision'],appointment=aid)
        form(client,'/companion/consent','/companion',adult='yes',agree='yes',version='companion-demo-v1')
        form(client,'/companion/subscribe','/companion',confirm='yes')
        reply=form(client,'/companion/chat','/companion',200,message='What should I do today?')
        assert 'Choose a target role' in reply.text
        # V30: exercise actual MCP loopback and stdio transport using a disposable secret.
        issued=form(client,'/connectors/issue','/connectors',200,platform='claude',agree='yes',password='synthetic-demo-password-24')
        connector_token=re.search(r'cos_demo_[A-Za-z0-9_-]{43}',issued.text).group()
        with tempfile.TemporaryDirectory(prefix='coach-mcp-') as d:
            token_path=Path(d)/'token';token_path.write_text(connector_token);token_path.chmod(0o600)
            import json
            messages=[{'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-11-25','capabilities':{},'clientInfo':{'name':'smoke','version':'1'}}},{'jsonrpc':'2.0','method':'notifications/initialized'},{'jsonrpc':'2.0','id':2,'method':'tools/list'},{'jsonrpc':'2.0','id':3,'method':'tools/call','params':{'name':'get_my_plan','arguments':{}}}]
            bridge=subprocess.run([sys.executable,'tools/companion_stdio.py','--port',base.rsplit(':',1)[1],'--token-file',str(token_path)],cwd=ROOT,input=''.join(json.dumps(m)+'\n' for m in messages),capture_output=True,text=True,timeout=15,check=True)
            outputs=[json.loads(l) for l in bridge.stdout.splitlines()]
            assert [r['id'] for r in outputs]==[1,2,3] and outputs[-1]['result']['structuredContent']['goals']
        print('PASS: actual loopback MCP and stdio bridge, initialized, tool discovery and private plan retrieval.')
        # V25: real HTTP owner emergency pause and recovery, with no external requests.
        def change_chat(target):
            html=owner.get('/readiness').text
            revision=re.search(r'name="revision" value="([^"]+)"',html).group(1)
            form(owner,'/readiness/chat-control','/readiness',target=target,revision=revision,confirm='yes',password=creds['owner@example.test'])
        change_chat('paused')
        form(client,'/companion/chat','/companion',503,message='What should I do today?')
        assert '988' in form(client,'/companion/chat','/companion',200,message='I want to die').text
        change_chat('running')
        form(client,'/companion/chat','/companion',200,message='What should I do today?')
        print('PASS: real HTTP emergency pause, crisis resource preservation, and owner-confirmed resume.')
        form(client,'/development/checkin','/development',available='15',worked='5',status='worked',blocker='time')
        assert client.get('/portal/export').json()['companion_checkins'][0]['available']==15
        assert owner.get('/companion').status_code==403
        assert client.get('/analytics').status_code==403
        assert owner.get('/analytics').status_code==200
        form(client,'/companion/withdraw','/companion')
        form(client,'/companion/chat','/companion',403,message='What should I do today?')
        assert not client.get('/portal/export').json()['companion_checkins']
        print('PASS: real HTTP customer signup, locked access, booking, synthetic elapsed time, owner approval, client confirmation, consent, simulated subscription, chat, check-in, privacy, withdrawal and access revocation.')


def browser_smoke(base, creds):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        executable = os.getenv('CHROMIUM_PATH')
        kwargs = {'executable_path': executable} if executable else {}
        b = p.chromium.launch(**kwargs)
        try:
            for role, width, height in [('owner',1440,900),('client',390,844)]:
                context = b.new_context(viewport={'width':width,'height':height})
                page = context.new_page()
                page.goto(base+'/login', timeout=10000)
                page.locator('[name=email]').fill(role+'@example.test')
                page.locator('[name=password]').fill(creds[role+'@example.test'])
                page.get_by_role('button',name='Sign in',exact=True).click()
                page.wait_for_url(base+('/owner' if role=='owner' else '/portal'))
                if role=='owner':
                    page.goto(base+'/readiness'); assert page.get_by_role('heading',name='Release readiness').is_visible()
                else:
                    page.goto(base+'/onboarding'); assert page.get_by_role('heading',name='Set up your companion').is_visible()
                    page.locator('form[action="/onboarding/book"] input[name=agree]').check()
                    page.get_by_role('button',name='Book initial session').click()
                    assert page.get_by_text('Waiting for your questionnaire',exact=True).is_visible()
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1'), role
                context.close()
            print('PASS: Chromium desktop owner login/readiness and mobile client login/initial booking.')
        finally:
            b.close()


if __name__ == '__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser',action='store_true',help='Also run optional Chromium smoke checks.')
    run(parser.parse_args().browser)
