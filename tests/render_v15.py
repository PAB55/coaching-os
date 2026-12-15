"""Offline render of the owner readiness page, using actual authenticated HTML."""
import sys,tempfile,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_workflows import login,token
from render_preview import render
from playwright.sync_api import sync_playwright
import app as a

def main():
    with tempfile.TemporaryDirectory() as d:
        a.DB=Path(d)/'demo.sqlite3';creds=a.init(True);o=login('owner@example.test',creds)
        assert o.post('/business/tick',data={'csrf':token(o,'/operations')},follow_redirects=False).status_code==303
        response=o.get('/readiness');assert response.status_code==200
        html=render(response.text).replace('<script defer src="/static/install.js"></script>','')
        with sync_playwright() as p:
            b=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),args=['--no-sandbox'])
            for width in (1440,390):
                page=b.new_page(viewport={'width':width,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.route('**/*',lambda route:route.abort());page.set_content(html,wait_until='domcontentloaded')
                assert page.locator('h1').count()==1 and 'Production locked' in page.locator('main').inner_text()
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2'),width
                assert not errors,errors
                page.screenshot(path=str(a.ROOT/'previews'/f'v15-readiness-{width}.png'),full_page=True);page.close();print(width,'PASS')
            b.close()
if __name__=='__main__':main()
