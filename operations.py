"""Sandbox disaster recovery and operational diagnostics; not production authorization."""
import os, sqlite3, secrets, time, json, tempfile, getpass, hashlib, re
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag
from fastapi import Request

MAGIC=b'COSBACKUP\x01'
LIMIT=160*1024*1024
SCHEMA='''CREATE TABLE IF NOT EXISTS operation_runs(kind TEXT PRIMARY KEY,finished INTEGER NOT NULL,summary TEXT NOT NULL);'''

def providers_requested():
    return any(os.getenv(k)==v for k,v in [('STRIPE_INTAKE_MODE','test-only'),('STRIPE_MEMBERSHIP_MODE','test-only'),('EMAIL_TEST_MODE','resend-sink'),('COMPANION_PROVIDER_ENABLED','synthetic-only')])

def offline_restore(c):
    return bool(c.execute("SELECT 1 FROM settings WHERE key='restored_offline' AND value='1'").fetchone())

def assert_offline(a):
    if providers_requested() and a.DB.is_file():
        with a.db() as c:
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='settings'").fetchone() and offline_restore(c):
                raise RuntimeError('Restored drill database: turn off all external provider modes.')

def key(passphrase,salt):
    if not 16<=len(passphrase)<=512:raise ValueError('Use a unique backup passphrase of 16–512 characters.')
    return hashlib.scrypt(passphrase.encode(),salt=salt,n=65536,r=8,p=1,maxmem=128*1024*1024,dklen=32)

def assert_synthetic_addresses(c):
    # A sandbox may be imported or edited outside the app. Validate every known
    # address-bearing table, not just login accounts. Never print the value.
    for table,column in (('users','email'),('leads','email'),('outbox','recipient'),('suppression','email'),('campaign_targets','email')):
        for (address,) in c.execute(f'SELECT {column} FROM {table}'):
            if not isinstance(address,str) or len(address)>254 or not re.fullmatch(r'[^\s@]+@example\.test',address,re.I):
                raise ValueError('Non-synthetic or invalid address detected; sandbox operation refused.')


def validate(c):
    if c.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:raise ValueError('Database integrity check failed.')
    if c.execute('PRAGMA foreign_key_check').fetchone():raise ValueError('Database foreign key check failed.')
    tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not {'users','settings','sessions','appointments','companion_intakes','course_media','stripe_membership_orders','access_tokens','checkouts'}.issubset(tables):raise ValueError('Not a supported Coaching OS V14+ database.')
    assert_synthetic_addresses(c)
    # Older supported archives need not have feedback; newer archives must preserve its owner boundary.
    if 'companion_coaching_feedback' in tables:
        if 'companion_goals' not in tables:raise ValueError('Feedback goal ownership integrity check failed.')
        import coaching_feedback
        coaching_feedback.assert_integrity(c)
    if not c.execute("SELECT 1 FROM users WHERE role='owner'").fetchone():raise ValueError('No owner account in backup.')

def safe_write(path,data):
    path=Path(path);parent=path.parent
    if not parent.is_dir():raise ValueError('Destination directory must already exist.')
    # Exclusive destination; publish only after fsync, without replacing any existing file.
    fd,name=tempfile.mkstemp(prefix='.coaching-',dir=parent)
    try:
        with os.fdopen(fd,'wb') as out:out.write(data);out.flush();os.fsync(out.fileno())
        os.link(name,path)
    finally:os.unlink(name)

def backup(source,target,passphrase):
    source=Path(source);target=Path(target)
    if not source.is_file() or source.resolve()==target.resolve():raise ValueError('Choose an existing database and a different backup destination.')
    if target.exists():raise FileExistsError('Backup destination already exists.')
    with sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True,timeout=10) as src, sqlite3.connect(':memory:') as snapshot:
        if src.execute('PRAGMA page_count').fetchone()[0]*src.execute('PRAGMA page_size').fetchone()[0]>LIMIT:raise ValueError('Database exceeds sandbox backup limit.')
        src.backup(snapshot);validate(snapshot);data=snapshot.serialize()
    if len(data)>LIMIT:raise ValueError('Backup exceeds size limit.')
    salt=secrets.token_bytes(16);nonce=secrets.token_bytes(12);header=MAGIC+salt+nonce
    safe_write(target,header+AESGCM(key(passphrase,salt)).encrypt(nonce,data,header))
    return {'status':'encrypted','bytes':target.stat().st_size}

def read_backup(path,passphrase):
    path=Path(path);offset=len(MAGIC)+28
    if not path.is_file() or path.stat().st_size>LIMIT+offset+16:raise ValueError('Missing or oversized backup.')
    data=path.read_bytes()
    if len(data)<offset+16 or not data.startswith(MAGIC):raise ValueError('Invalid backup format.')
    salt=data[len(MAGIC):len(MAGIC)+16];nonce=data[len(MAGIC)+16:offset]
    try:return AESGCM(key(passphrase,salt)).decrypt(nonce,data[offset:],data[:offset])
    except InvalidTag:raise ValueError('Backup authentication failed (wrong passphrase or damaged file).') from None

def verify_or_restore(path,passphrase,target=None):
    if target is not None and (Path(target).exists() or Path(target).resolve()==Path(path).resolve()):raise FileExistsError('Restore requires a new destination; never overwrite.')
    data=read_backup(path,passphrase)
    with sqlite3.connect(':memory:') as c:
        c.deserialize(data);c.execute('PRAGMA trusted_schema=OFF');c.execute('PRAGMA foreign_keys=ON');validate(c)
        counts={t:c.execute(f'SELECT count(*) FROM {t}').fetchone()[0] for t in ('users','appointments','course_media')}
        if target is not None:
            for table in ('sessions','access_tokens','checkouts','rate_limits'):c.execute(f'DELETE FROM {table}')
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='companion_connector_tokens'").fetchone():c.execute('DELETE FROM companion_connector_tokens')
            c.execute("INSERT INTO settings VALUES('restored_offline','1') ON CONFLICT(key) DO UPDATE SET value='1'")
            c.execute("UPDATE settings SET value=? WHERE key='webhook_key'",(secrets.token_hex(32),))
            c.execute("UPDATE companion_memory SET nonce=?",(secrets.token_hex(32),))
            c.commit();validate(c);safe_write(target,c.serialize())
    return {'status':'restored_offline' if target is not None else 'verified','counts':counts}

def record(c,kind,counts):
    c.execute('INSERT INTO operation_runs VALUES(?,?,?) ON CONFLICT(kind) DO UPDATE SET finished=excluded.finished,summary=excluded.summary',(kind,int(time.time()),json.dumps(counts,sort_keys=True)))

def register(a):
    import service_control
    from request_security import bounded_body, token_equal
    from urllib.parse import parse_qs
    @a.app.get('/readiness')
    def view(req:Request):
        with a.db() as c:
            a.auth(c,req,'owner');last=a.one(c,"SELECT * FROM operation_runs WHERE kind='local_reminders'")
            age=max(0,int(time.time())-last['finished']) if last else None
            health='Not run' if age is None else ('Recent' if age<7200 else 'Stale')
            counts=json.loads(last['summary']) if last else {}
            owners=a.scalar(c,"SELECT COUNT(*) FROM users WHERE role='owner'")
            mfa=a.scalar(c,"SELECT COUNT(*) FROM mfa JOIN users ON users.id=mfa.user_id WHERE role='owner' AND active=1")
            return a.page(req,c,'readiness.html',health=health,age=age,counts=counts,owners=owners,mfa=mfa,restored=offline_restore(c),provider=providers_requested(),chat_control=service_control.state(c))


    @a.app.post('/readiness/chat-control')
    async def chat_control(req:Request):
        if req.headers.get('origin') and req.headers['origin']!=str(req.base_url).rstrip('/'):a.fail(403,'Invalid origin.')
        if not req.headers.get('content-type','').startswith('application/x-www-form-urlencoded'):a.fail(415,'Invalid form.')
        try:f={k:v[-1] for k,v in parse_qs((await bounded_body(req,2048)).decode(),max_num_fields=5).items()}
        except (UnicodeError,ValueError):a.fail(400,'Invalid form.')
        with a.db(True) as c:
            u=a.auth(c,req,'owner')
            if not token_equal(u['csrf'],f.get('csrf','')) or f.get('confirm')!='yes':a.fail(403,'Explicit confirmation required.')
            if not a.verify(f.get('password',''),u['password']):a.fail(403,'Current password required.')
            try:service_control.change(a,c,u,f.get('target'),f.get('revision'))
            except ValueError as e:a.fail(409,str(e))
        return a.redirect('/readiness','Chat control updated. Review existing billing obligations separately.')

def cli(command,source,file,destination=None):
    if os.getenv('APP_ENV','sandbox')!='sandbox':raise ValueError('Sandbox only.')
    pw=getpass.getpass('Backup passphrase: ')
    if command=='backup':
        if pw!=getpass.getpass('Confirm passphrase: '):raise ValueError('Passphrases do not match.')
        return backup(source,file,pw)
    if command=='restore-backup' and not destination:raise ValueError('Use --destination for a new database path.')
    return verify_or_restore(file,pw,destination if command=='restore-backup' else None)
