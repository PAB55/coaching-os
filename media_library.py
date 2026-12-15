"""Synthetic course attachments; bounded bytes, gated downloads, no inline execution."""
from request_security import bounded_body, token_equal
import hashlib,hmac,re,secrets
from urllib.parse import parse_qs,unquote
from fastapi import Request
from fastapi.responses import Response,JSONResponse
SCHEMA='''CREATE TABLE IF NOT EXISTS course_media(id TEXT PRIMARY KEY,course TEXT NOT NULL,title TEXT NOT NULL,mime TEXT NOT NULL,size INTEGER NOT NULL,digest TEXT NOT NULL,content BLOB NOT NULL,enabled INTEGER NOT NULL DEFAULT 0,created INTEGER NOT NULL DEFAULT (unixepoch()));'''
LIMITS={'application/pdf':8*1024*1024,'video/mp4':20*1024*1024}
def signature(mime,b):return b.startswith(b'%PDF-') if mime=='application/pdf' else len(b)>=12 and b[4:8]==b'ftyp'
def visible(a,c,uid,course):
    import engagement
    return engagement.eligible(a,c,uid) and bool(a.one(c,'SELECT 1 FROM companion_course_catalog WHERE course=? AND enabled=1',course) and a.one(c,'SELECT 1 FROM companion_enrollments WHERE user_id=? AND course=?',uid,course))
def register(a):
    import courses
    @a.app.get('/library')
    def view(req:Request):
        with a.db() as c:
            u=a.auth(c,req);owner=u['role']=='owner';catalog=courses.catalog(c);rows=a.allrows(c,'SELECT id,course,title,mime,size,digest,enabled FROM course_media ORDER BY created DESC,id')
            return a.page(req,c,'media_library.html',owner=owner,courses=catalog,rows=[dict(r,course_title=catalog.get(r['course'],('Archived',))[0]) for r in rows if owner or (r['enabled'] and visible(a,c,u['id'],r['course']))])
    @a.app.post('/library/upload')
    async def upload(req:Request):
        if req.headers.get('origin') and req.headers['origin']!=str(req.base_url).rstrip('/'):a.fail(403,'Invalid origin.')
        mime=req.headers.get('content-type','');course=req.headers.get('x-course','');title=unquote(req.headers.get('x-title','')).strip()
        with a.db() as c:
            u=a.auth(c,req,'owner')
            if not token_equal(u['csrf'],req.headers.get('x-csrf','')) or req.headers.get('x-reviewed')!='yes':a.fail(403,'Review and CSRF required.')
            if course not in courses.catalog(c):a.fail(404,'Course not found.')
        if mime not in LIMITS or not 1<=len(title)<=100 or any(ord(x)<32 for x in title):a.fail(400,'PDF or MP4 and a valid title required.')
        data=bytearray()
        async for chunk in req.stream():
            data.extend(chunk)
            if len(data)>LIMITS[mime]:a.fail(413,'File too large.')
        if not signature(mime,data):a.fail(400,'Unexpected file signature.')
        digest=hashlib.sha256(data).hexdigest();key=secrets.token_hex(16)
        with a.db(True) as c:
            u=a.auth(c,req,'owner')
            if not token_equal(u['csrf'],req.headers.get('x-csrf','')):a.fail(403,'Session changed.')
            if a.scalar(c,'SELECT COUNT(*) FROM course_media WHERE course=?',course)>=10 or a.scalar(c,'SELECT SUM(size) FROM course_media')+len(data)>100*1024*1024:a.fail(409,'Sandbox storage limit reached.')
            if a.one(c,'SELECT 1 FROM course_media WHERE course=? AND digest=?',course,digest):a.fail(409,'Duplicate attachment.')
            c.execute('INSERT INTO course_media(id,course,title,mime,size,digest,content) VALUES(?,?,?,?,?,?,?)',(key,course,title,mime,len(data),digest,bytes(data)));a.audit(c,u,'course_media_uploaded_hidden',key)
        return JSONResponse({'id':key,'status':'hidden'},status_code=201)
    @a.app.post('/library/toggle')
    async def toggle(req:Request):
        if req.headers.get('origin') and req.headers['origin']!=str(req.base_url).rstrip('/'):a.fail(403,'Invalid origin.')
        if not req.headers.get('content-type','').startswith('application/x-www-form-urlencoded'):a.fail(415,'Invalid form.')
        raw=await bounded_body(req,2048)
        try:f={k:v[-1] for k,v in parse_qs(raw.decode(),max_num_fields=6).items()}
        except (ValueError,UnicodeError):a.fail(400,'Invalid form.')
        with a.db(True) as c:
            u=a.auth(c,req,'owner')
            if not token_equal(u['csrf'],f.get('csrf','')):a.fail(403,'Invalid CSRF.')
            key=f.get('id','');enabled=f.get('enabled','')
            if not a.one(c,'SELECT 1 FROM course_media WHERE id=?',key):a.fail(404,'File missing.')
            if enabled not in ('0','1') or (enabled=='1' and f.get('reviewed')!='yes'):a.fail(400,'Review required.')
            c.execute('UPDATE course_media SET enabled=? WHERE id=?',(int(enabled),key));a.audit(c,u,'course_media_visibility',key)
            return a.redirect('/library')
    @a.app.get('/library/file/{key}')
    def download(req:Request,key:str):
        with a.db() as c:
            u=a.auth(c,req);r=a.one(c,'SELECT course,mime,size,digest,enabled FROM course_media WHERE id=?',key)
            if not r or (u['role']!='owner' and (not r['enabled'] or not visible(a,c,u['id'],r['course']))):a.fail(404,'File unavailable.')
            data=a.one(c,'SELECT content FROM course_media WHERE id=?',key)[0]
            if len(data)!=r['size'] or hashlib.sha256(data).hexdigest()!=r['digest']:a.fail(503,'File integrity check failed.')
            ext='pdf' if r['mime']=='application/pdf' else 'mp4'
            return Response(data,media_type='application/octet-stream',headers={'Content-Disposition':f'attachment; filename="course-resource-{key}.{ext}"','Cache-Control':'no-store'})
