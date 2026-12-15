"""Private Linux staging runtime; synthetic data only, no external providers."""
import argparse
import contextlib
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
import threading
import time
from urllib.request import build_opener, ProxyHandler

PROVIDER_PREFIXES = ('STRIPE_', 'COMPANION_', 'EMAIL_', 'RESEND_', 'ONBOARDING_')
PROVIDER_KEYS = {'OPENAI_API_KEY', 'ANTHROPIC_API_KEY'}
DB_NAME = 'staging.sqlite3'
CREDENTIALS = 'demo-credentials.json'


def configure(directory):
    if os.getenv('APP_ENV', 'sandbox') != 'sandbox':
        raise ValueError('Public production is not supported.')
    if any(v and (k.startswith(PROVIDER_PREFIXES) or k in PROVIDER_KEYS) for k, v in os.environ.items()):
        raise ValueError('Remove inherited provider configuration before running private staging.')
    directory = Path(directory).absolute()
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError('Create a dedicated private staging directory first.')
    info = directory.stat()
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
        raise ValueError('Staging directory must belong to this account and have mode 0700.')
    for name in (DB_NAME, DB_NAME+'-wal', DB_NAME+'-shm', DB_NAME+'-journal', CREDENTIALS, 'runtime.lock'):
        p = directory / name
        if p.is_symlink() or (p.exists() and (not p.is_file() or p.stat().st_uid != os.getuid() or p.stat().st_nlink != 1 or stat.S_IMODE(p.stat().st_mode) & 0o077)):
            raise ValueError('Unsafe staging file permissions or type.')
    os.environ.update(APP_ENV='sandbox', COACH_DB=str(directory / DB_NAME))
    return directory


@contextlib.contextmanager
def lock(directory):
    fd = os.open(directory/'runtime.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Another staging runtime or maintenance command holds the lock.') from None
        yield
    finally:
        os.close(fd)


def validate(directory, *, full=True):
    import operations
    db = directory / DB_NAME
    if not db.is_file():
        raise ValueError('Initialize private staging first.')
    with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True, timeout=3)) as c:
        c.execute('PRAGMA query_only=ON')
        c.execute('PRAGMA trusted_schema=OFF')
        if full:
            operations.validate(c)
        if c.execute("SELECT 1 FROM users WHERE email NOT LIKE '%@example.test' LIMIT 1").fetchone():
            raise ValueError('Non-synthetic account detected.')
        row = c.execute("SELECT finished FROM operation_runs WHERE kind='local_reminders'").fetchone()
        return row[0] if row else None


def initialize(directory):
    import app as a
    with lock(directory):
        if (directory/DB_NAME).exists() or (directory/CREDENTIALS).exists():
            raise ValueError('Refusing to overwrite existing staging data or credentials.')
        credentials = a.init(seed=True)
        if not credentials:
            raise ValueError('No new synthetic accounts created.')
        # Exclusive file, never write credentials to service output.
        import operations
        operations.safe_write(directory/CREDENTIALS, json.dumps(credentials).encode())
        validate(directory)


def tick(a):
    import business, intelligence
    with a.db(True) as c:
        if a.one(c,"SELECT 1 FROM users WHERE email NOT LIKE '%@example.test' LIMIT 1"):
            raise ValueError('Non-synthetic account detected.')
        intelligence.prune(c, int(time.time()))
        # Only simulated local workflows, deliberately no Stripe or email adapter.
        return business.process(a,c)


def serve(directory, port, interval):
    import app as a
    import uvicorn
    with lock(directory):
        validate(directory)
        a.init(seed=False)
        tick(a)
        config = uvicorn.Config(a.app, host='127.0.0.1', port=port, access_log=False,
                                proxy_headers=False, limit_concurrency=32, timeout_keep_alive=5)
        server = uvicorn.Server(config)
        stop = threading.Event()
        failed = threading.Event()
        def worker():
            while not stop.wait(interval):
                try:
                    tick(a)
                except Exception:
                    # Do not log client records or raw exceptions. Fail the service.
                    print('Staging worker failed; stopping web service.', file=sys.stderr, flush=True)
                    failed.set(); server.should_exit = True
                    return
        thread = threading.Thread(target=worker, name='staging-worker', daemon=True)
        thread.start()
        try:
            server.run()
        finally:
            stop.set(); thread.join(timeout=15)
        if failed.is_set() or thread.is_alive() or not server.started:
            raise ValueError('Staging service did not finish cleanly.')


def check(directory, port, interval):
    # Check current runtime, not just configuration. Never use environment HTTP proxies.
    heartbeat = validate(directory, full=False)
    with build_opener(ProxyHandler({})).open(f'http://127.0.0.1:{port}/health', timeout=3) as response:
        health = json.loads(response.read(1024))
    if health != {'status':'ok','mode':'sandbox','live':False}:
        raise ValueError('Unexpected web health response.')
    if heartbeat is None or not -5 <= time.time()-heartbeat <= max(30, interval*3):
        raise ValueError('Staging background worker heartbeat is absent or stale.')
    return {'web':'healthy','worker':'recent','production_ready':False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=['init','serve','check'])
    p.add_argument('--directory', type=Path, required=True)
    p.add_argument('--port', type=int, default=8000)
    p.add_argument('--interval', type=int, default=60)
    args = p.parse_args()
    if not 1024 <= args.port <= 65535 or not 5 <= args.interval <= 3600:
        p.error('Port 1024–65535, worker interval 5–3600 seconds.')
    os.umask(0o077)
    try:
        directory = configure(args.directory)
        if args.command == 'init':
            initialize(directory)
            print('Private staging initialized. Read the synthetic credentials file locally; never commit it.')
        elif args.command == 'serve':
            serve(directory,args.port,args.interval)
        else:
            print(json.dumps(check(directory,args.port,args.interval)))
    except (ValueError, OSError, sqlite3.Error, RuntimeError):
        print('Private staging operation failed. Check directory permissions, provider environment, database and service status; no production access enabled.',file=sys.stderr)
        return 1
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
