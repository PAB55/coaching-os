"""Owner-authored synthetic curricula. Published versions are immutable."""
from request_security import bounded_body, token_equal
import json, secrets, hmac
from fastapi import Request
from urllib.parse import parse_qs

SCHEMA='''
CREATE TABLE IF NOT EXISTS course_drafts(id TEXT PRIMARY KEY, family TEXT NOT NULL, title TEXT NOT NULL, lessons TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS course_versions(course TEXT PRIMARY KEY, family TEXT NOT NULL, version INTEGER NOT NULL, title TEXT NOT NULL, lessons TEXT NOT NULL, UNIQUE(family,version));
'''

def catalog(c):
    import engagement
    return {**engagement.COURSES, **{r['course']:(r['title'],json.loads(r['lessons'])) for r in c.execute('SELECT * FROM course_versions ORDER BY family,version')}}

def clean(a,f):
    title=f.get('title','').strip()
    if not 1<=len(title)<=100:a.fail(400,'Enter a title of 1–100 characters.')
    lessons=[]
    for i in range(8):
        row=[f.get(f'{k}{i}','').strip() for k in ('lesson','body','exercise')]
        if not any(row):continue
        if not all(row) or any(len(v)>limit for v,limit in zip(row,(100,1500,1000))):a.fail(400,'Each lesson needs a title, body and exercise within the stated limits.')
        lessons.append(row)
    if not lessons:a.fail(400,'Add at least one complete lesson.')
    return title,json.dumps(lessons,ensure_ascii=False)

def register(a):
    @a.app.get('/courses/builder')
    def builder(req:Request,draft:str=''):
        with a.db() as c:
            a.auth(c,req,'owner')
            selected=a.one(c,'SELECT * FROM course_drafts WHERE id=?',draft) if draft else None
            if draft and not selected:a.fail(404,'Draft not found.')
            return a.page(req,c,'course_builder.html',draft=selected,lessons=json.loads(selected['lessons']) if selected else [],drafts=a.allrows(c,'SELECT * FROM course_drafts ORDER BY title,id'),versions=a.allrows(c,'SELECT * FROM course_versions ORDER BY family,version DESC'))
    @a.app.post('/courses/builder/{action}')
    async def mutate(req:Request,action:str):
        if req.headers.get('origin') and req.headers['origin']!=str(req.base_url).rstrip('/'):a.fail(403,'Invalid origin.')
        if not req.headers.get('content-type','').startswith('application/x-www-form-urlencoded'):a.fail(415,'Invalid form.')
        raw=await bounded_body(req,100000)
        try:f={k:v[-1] for k,v in parse_qs(raw.decode(),keep_blank_values=True,max_num_fields=35).items()}
        except (ValueError,UnicodeError):a.fail(400,'Invalid form.')
        with a.db(True) as c:
            u=a.auth(c,req,'owner')
            if not token_equal(u['csrf'],f.get('csrf','')):a.fail(403,'Invalid CSRF.')
            key=f.get('draft','');draft=a.one(c,'SELECT * FROM course_drafts WHERE id=?',key) if key else None
            if key and not draft:a.fail(404,'Draft not found.')
            if draft and f.get('revision')!=str(draft['revision']):a.fail(409,'Draft changed. Reload before continuing.')
            if action=='save':
                title,lessons=clean(a,f)
                if draft:c.execute('UPDATE course_drafts SET title=?,lessons=?,revision=revision+1 WHERE id=?',(title,lessons,key))
                else:
                    key=secrets.token_hex(12);c.execute('INSERT INTO course_drafts(id,family,title,lessons) VALUES(?,?,?,?)',(key,key,title,lessons))
                a.audit(c,u,'course_draft_saved',key)
                return a.redirect('/courses/builder?draft='+key)
            if action=='revise':
                if draft:a.fail(400,'Invalid draft.')
                v=a.one(c,'SELECT * FROM course_versions WHERE course=?',f.get('course',''))
                if not v:a.fail(404,'Version not found.')
                key=secrets.token_hex(12);c.execute('INSERT INTO course_drafts(id,family,title,lessons) VALUES(?,?,?,?)',(key,v['family'],v['title'],v['lessons']))
                a.audit(c,u,'course_revision_started',key);return a.redirect('/courses/builder?draft='+key)
            if not draft:a.fail(404,'Draft not found.')
            if action=='publish':
                if f.get('reviewed')!='yes':a.fail(400,'Review the saved synthetic curriculum before publishing.')
                version=a.scalar(c,'SELECT MAX(version) FROM course_versions WHERE family=?',draft['family'])+1
                course=f"custom-{draft['family']}-v{version}"
                c.execute('INSERT INTO course_versions VALUES(?,?,?,?,?)',(course,draft['family'],version,draft['title'],draft['lessons']))
                # Explicit separate enablement via existing catalog control.
                c.execute('INSERT INTO companion_course_catalog VALUES(?,0)',(course,))
                a.audit(c,u,'course_version_published_hidden',course)
            elif action=='delete':a.audit(c,u,'course_draft_deleted',key)
            else:a.fail(404,'Unknown action.')
            c.execute('DELETE FROM course_drafts WHERE id=?',(key,))
            return a.redirect('/courses/builder')
