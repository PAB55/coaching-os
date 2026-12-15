"""Offline Chromium renders of real HTTP responses, no actual provider calls."""
import sys,tempfile,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_workflows import login,token
from test_onboarding import prepare,book
from test_companion import post
from render_preview import render
import app as a,companion
from playwright.sync_api import sync_playwright

def main():
    with tempfile.TemporaryDirectory() as d:
        a.DB=Path(d)/'preview.sqlite3';creds=a.init(True)
        o=login('owner@example.test',creds);c=login('client@example.test',creds);other=login('other@example.test',creds)
        book(other);prepare(c,o);assert post(c,'consent',adult='yes',agree='yes',version=companion.VERSION).status_code==303;assert post(c,'subscribe',confirm='yes').status_code==303
        assert o.post('/library/upload',content=b'%PDF-1.7\nSynthetic fixture\n%%EOF',headers={'Content-Type':'application/pdf','X-CSRF':token(o,'/library'),'X-Course':'weekly-v1','X-Title':'Sample%20worksheet','X-Reviewed':'yes'}).status_code==201
        out=a.ROOT/'previews';out.mkdir(exist_ok=True)
        with sync_playwright() as p:
            b=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),args=['--no-sandbox']);errors=[]
            for name,client,path,width in [('v14-security',o,'/security',1440),('v14-delivery',o,'/delivery',1440),('v14-meetings',o,'/meetings',1440),('v14-referrals',o,'/referrals',1440),('v14-library',o,'/library',1440),('v14-voice',c,'/companion',390)]:
                r=client.get(path);assert r.status_code==200
                page=b.new_page(viewport={'width':width,'height':900});page.on('pageerror',lambda e:errors.append(str(e)))
                # Offline render, remove external fetches. Inline only local CSS and app-owned script.
                html=render(r.text).replace('<script defer src="/static/install.js"></script>','')
                for asset in ('voice.js','media-upload.js'):
                    html=html.replace(f'<script defer src="/static/{asset}"></script>',f'<script>document.addEventListener("DOMContentLoaded",()=>{{{(a.ROOT/"static"/asset).read_text()}}})</script>')
                page.route('**/*',lambda route:route.abort());page.set_content(html,wait_until='domcontentloaded');assert page.locator('h1').count()==1
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2'),name
                page.screenshot(path=str(out/(name+'.png')),full_page=True);page.close();print(name,'PASS',flush=True)
            b.close();assert not errors,errors
if __name__=='__main__':main()
