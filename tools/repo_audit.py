"""Limited staged-source hygiene check. Never prints matched credential values."""
import re
import subprocess
from pathlib import PurePosixPath

ALLOWED={'.py','.sql','.md','.html','.css','.js','.json','.txt','.yml','.yaml','.png','.svg','.webmanifest'}
BLOCKED_PARTS={'.git','.venv','venv','data','__pycache__','.pytest_cache','node_modules','backups','secrets','exports','settings.local.json','demo-credentials.json','runtime.lock','.coaching-turnkey'}
PATTERNS=[
    re.compile(rb'cos_demo_[A-Za-z0-9_-]{43}'),
    re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----'),
    re.compile(rb'(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{20,}'),
    re.compile(rb'gh[pousr]_[A-Za-z0-9]{30,}'),
    re.compile(rb'github_pat_[A-Za-z0-9_]{40,}'),
    re.compile(rb'sk-(?:proj-|ant-)[A-Za-z0-9_-]{30,}'),
    re.compile(rb'whsec_[A-Za-z0-9]{24,}'),
    re.compile(rb'AKIA[A-Z0-9]{16}'),
]


def inspect(path, blob, mode='100644'):
    p=PurePosixPath(path)
    if mode not in ('100644','100755') or any(x.lower() in BLOCKED_PARTS for x in p.parts):
        return 'non-source path or unsafe file mode'
    if p.name not in ('.env.example','.gitignore','.dockerignore','Dockerfile') and (p.name.startswith('.env') or p.suffix.lower() not in ALLOWED):
        return 'not an allowed source/documentation file'
    if blob.startswith(b'SQLite format 3\x00') or blob.startswith(b'PK\x03\x04'):
        return 'database or archive payload'
    if len(blob)>8*1024*1024:
        return 'file exceeds source review size limit'
    if any(p.search(blob) for p in PATTERNS):
        return 'possible credential pattern (value withheld)'
    return None


def audit():
    raw=subprocess.check_output(['git','ls-files','--stage','-z'])
    entries=[e for e in raw.split(b'\0') if e]
    if not entries:
        raise SystemExit('No staged or tracked files. Run git add after reviewing source.')
    bad=0
    for e in entries:
        meta,path=e.split(b'\t',1);mode,oid,stage=meta.decode().split();name=path.decode('utf-8',errors='replace')
        if stage!='0':
            print(f'FAIL {name}: unresolved index entry');bad+=1;continue
        if mode not in ('100644','100755'):
            print(f'FAIL {name}: unsafe file mode');bad+=1;continue
        blob=subprocess.check_output(['git','cat-file','blob',oid])
        issue=inspect(name,blob,mode)
        if issue: print(f'FAIL {name}: {issue}');bad+=1
    print(f'Checked {len(entries)} index entries; {bad} flagged. Limited heuristic; manually inspect all staged content.')
    return int(bool(bad))

if __name__=='__main__':
    raise SystemExit(audit())
