"""Owner-managed video meeting references, private appointment-bound access. No provider creation."""
from request_security import bounded_body, token_equal
from datetime import datetime,timezone,timedelta
import re,hmac
from urllib.parse import parse_qs,urlsplit
from fastapi import Request
from fastapi.responses import RedirectResponse
SCHEMA='''CREATE TABLE IF NOT EXISTS meeting_links(appointment_id INTEGER PRIMARY KEY REFERENCES appointments(id),url TEXT NOT NULL,updated INTEGER NOT NULL);'''
def valid(url):
    if len(url)>250 or any(ord(c)<33 or ord(c)>126 for c in url):return False
    try:p=urlsplit(url)
    except ValueError:return False
    # Only simple Google Meet room links. No arbitrary query or redirect target.
    return p.scheme=='https' and p.netloc=='meet.google.com' and not p.query and not p.fragment and bool(re.fullmatch(r'/[a-z]{3}-[a-z]{4}-[a-z]{3}',p.path))
def eligible(r,now):return r['status']=='booked' and datetime.fromisoformat(r['starts'])-timedelta(minutes=15)<=now<=datetime.fromisoformat(r['ends'])+timedelta(minutes=15)
def register(a):
    @a.app.get('/meetings')
    def view(req:Request):
        with a.db() as c:
            u=a.auth(c,req);owner=u['role']=='owner';rows=a.allrows(c,"SELECT a.id,a.status,s.starts,s.ends,m.url FROM appointments a JOIN slots s ON s.id=a.slot_id LEFT JOIN meeting_links m ON m.appointment_id=a.id WHERE a.user_id IS NOT NULL AND a.status='booked' "+('' if owner else 'AND a.user_id=? ')+"ORDER BY s.starts",*([] if owner else [u['id']]))
            now=datetime.now(timezone.utc)
            return a.page(req,c,'meetings.html',rows=[dict(r,can_join=bool(r['url'] and eligible(r,now))) for r in rows],owner=owner)
    @a.app.post('/meetings/{action}')
    async def act(req:Request,action:str):
        if req.headers.get('origin') and req.headers['origin']!=str(req.base_url).rstrip('/'):a.fail(403,'Invalid origin.')
        if not req.headers.get('content-type','').startswith('application/x-www-form-urlencoded'):a.fail(415,'Invalid form.')
        raw=await bounded_body(req,4096)
        try:f={k:v[-1] for k,v in parse_qs(raw.decode(),max_num_fields=6).items()}
        except (ValueError,UnicodeError):a.fail(400,'Invalid form.')
        with a.db(True) as c:
            u=a.auth(c,req);uid=u['id'];aid=a.integer(f.get('id'))
            if not token_equal(u['csrf'],f.get('csrf','')):a.fail(403,'Invalid CSRF.')
            r=a.one(c,"SELECT a.*,s.starts,s.ends,m.url FROM appointments a JOIN slots s ON s.id=a.slot_id LEFT JOIN meeting_links m ON m.appointment_id=a.id WHERE a.id=?",aid)
            if not r or r['user_id'] is None or (u['role']!='owner' and r['user_id']!=uid):a.fail(404,'Appointment unavailable.')
            if r['status']!='booked':a.fail(409,'Appointment not booked.')
            if action=='join':
                if f.get('confirm')!='yes' or not eligible(r,datetime.now(timezone.utc)) or not r['url'] or not valid(r['url']):a.fail(403,'Meeting unavailable or consent missing.')
                a.audit(c,u,'meeting_link_opened',aid);return RedirectResponse(r['url'],303)
            if u['role']!='owner':a.fail(403,'Owner required.')
            if action=='set':
                url=f.get('url','')
                if not valid(url) or f.get('confirm')!='yes':a.fail(400,'Use a dedicated test Google Meet room link.')
                if a.one(c,'SELECT 1 FROM meeting_links WHERE url=? AND appointment_id!=?',url,aid):a.fail(409,'Use a unique room per appointment.')
                c.execute('INSERT INTO meeting_links VALUES(?,?,unixepoch()) ON CONFLICT(appointment_id) DO UPDATE SET url=excluded.url,updated=excluded.updated',(aid,url))
            elif action=='remove':c.execute('DELETE FROM meeting_links WHERE appointment_id=?',(aid,))
            else:a.fail(404,'Unknown action.')
            a.audit(c,u,'meeting_'+action,aid);return a.redirect('/meetings')
