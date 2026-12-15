from datetime import datetime, timezone
import app as a, pipeline
from test_workflows import env,login
from tools.repo_audit import inspect


def test_pipeline_aging_and_cohorts(env):
    now=datetime(2026,12,15,12,tzinfo=timezone.utc)
    with a.db(True) as c:
        c.execute("UPDATE leads SET created='2026-12-01',stage='contacted',marketing=1")
        c.execute("UPDATE lead_events SET created='2026-12-05'")
        def add(email,source,stage,created,event):
            id=c.execute('INSERT INTO leads(name,email,region,interest,source,stage,marketing,created) VALUES(?,?,?,?,?,?,1,?)',('Synthetic',email,'NY','Career',source,stage,created)).lastrowid
            c.execute('UPDATE lead_events SET created=? WHERE lead_id=?',(event,id));return id
        add('fresh@example.test','Workshop','new','2026-12-14','2026-12-14')
        waiting=add('waiting@example.test','Workshop','contacted','2026-12-09','2026-12-12')
        add('unknown@example.test','Website','new','2026-12-14','2026-12-17')
        add('converted@example.test','Workshop','converted','2026-12-01','2026-12-12')
        add('old@example.test','Workshop','converted','2026-10-01','2026-12-12')
        c.execute("INSERT INTO tasks(lead_id,title) VALUES(?, 'Review')",(waiting,))
        c.execute("INSERT INTO suppression(email) VALUES('lead@example.test')")
        r=pipeline.report(c,now);st={x['stage']:x for x in r['stages']}
        assert r['open']==4
        assert st['new']['fresh']==1 and st['new']['unknown']==1
        assert st['contacted']['waiting']==1 and st['contacted']['aged']==1
        assert st['contacted']['opted_in_without_task']==0
        assert next(x for x in r['cohorts'] if x['source']=='Workshop')=={'source':'Workshop','leads':3,'converted':1}
        assert all('email' not in x for x in r['stages']+r['cohorts'])


def test_pipeline_owner_only(env):
    o=login('owner@example.test',env);cl=login('client@example.test',env)
    page=o.get('/growth');assert page.status_code==200 and 'Open pipeline aging' in page.text and 'New inquiries in the last 30 days' in page.text
    assert cl.get('/growth').status_code==403


def test_repo_audit_denies_common_unsafe_payloads():
    assert inspect('app.py',b'print(1)') is None
    assert inspect('.env.example',b'# test placeholder') is None
    for path,blob,mode in [('data/foo.py',b'x','100644'),('.env',b'x','100644'),('dump.sqlite3',b'x','100644'),('hidden.txt',b'SQLite format 3\x00','100644'),('x.py',b'x','120000'),('x.py',b'sk_live_'+b'a'*32,'100644'),('doc.txt',b'-----BEGIN '+b'PRIVATE KEY-----','100644')]:
        assert inspect(path,blob,mode)
