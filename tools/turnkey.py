"""One-command, private synthetic owner setup. Never enables commercial operation."""
import argparse
import contextlib
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import sys
import tempfile
import venv

ROOT = Path(__file__).resolve().parents[1]
PROVIDER_PREFIXES = ('STRIPE_', 'COMPANION_', 'EMAIL_', 'RESEND_', 'ONBOARDING_', 'COACH_')
SKIP = {'.git', '.venv', 'data', '__pycache__', '.pytest_cache', 'backups', 'secrets', 'exports', 'node_modules'}


def clean_env():
    return {k:v for k,v in os.environ.items() if not k.startswith(PROVIDER_PREFIXES)
            and k not in ('APP_ENV', 'OPENAI_API_KEY', 'ANTHROPIC_API_KEY', 'PYTHONPATH', 'PYTHONHOME') } | {'APP_ENV':'sandbox'}


def private_directory(path):
    path = Path(path)
    if path.is_symlink():
        raise ValueError('Private directory must not be a symbolic link.')
    path.mkdir(mode=0o700, exist_ok=True)
    if not path.is_dir() or (os.name == 'posix' and (path.stat().st_uid != os.getuid() or stat.S_IMODE(path.stat().st_mode) & 0o077)):
        raise ValueError('Use a private directory owned by your account (0700 on POSIX).')
    return path


def workspace(root=ROOT):
    # Existing projects may have a permissive data directory from older demos.
    # Never change its permissions or import its contents. Use a separate ignored directory.
    return private_directory(root / '.coaching-turnkey')


@contextlib.contextmanager
def exclusive(directory):
    lock = directory / 'runtime.lock'
    try:
        lock.mkdir(mode=0o700)
    except FileExistsError:
        raise ValueError('Another setup/service may be running. Inspect the lock privately; do not delete while active.') from None
    try:
        yield
    finally:
        lock.rmdir()


def check_file(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError('Unexpected private file type.')
    if os.name == 'posix' and (path.stat().st_uid != os.getuid() or stat.S_IMODE(path.stat().st_mode) & 0o077):
        raise ValueError('Private file is not owned and restricted to this account.')


def source_digest(root=ROOT):
    # Only project source files, never demo data, environments, reports or local settings.
    h = hashlib.sha256()
    for directory, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIP and not d.startswith('.coaching-') and not (Path(directory)/d).is_symlink())
        for name in sorted(files):
            p = Path(directory)/name
            if p.is_symlink() or name == 'settings.local.json' or name.startswith('.env') and name != '.env.example':
                continue
            if p.suffix.lower() not in {'.py','.sql','.md','.html','.css','.js','.json','.txt','.yml','.yaml','.svg','.webmanifest'} and name not in {'.gitignore','.dockerignore','Dockerfile','.env.example'}:
                continue
            h.update(p.relative_to(root).as_posix().encode() + b'\0' + hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def interpreter(install=False, current=False, root=ROOT):
    if sys.version_info[:2] != (3,13):
        raise ValueError('Run this tool using Python 3.13; install it from python.org if absent.')
    if current:
        if install:
            raise ValueError('Do not install packages into the current interpreter; use the isolated environment.')
        return sys.executable
    env_dir = root / '.venv'
    exe = env_dir / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    if env_dir.is_symlink():
        raise ValueError('Unexpected virtual environment symbolic link.')
    if not exe.is_file():
        if not install:
            raise ValueError('No project environment. Run setup --install after authorizing dependency download.')
        if env_dir.exists():
            raise ValueError('Incomplete environment exists. Inspect it before retrying; nothing was deleted.')
        venv.EnvBuilder(with_pip=True).create(env_dir)
    if install:
        subprocess.run([str(exe),'-m','pip','--disable-pip-version-check','install','-r',str(root/'requirements.txt')],cwd=root,env=clean_env(),check=True)
    return str(exe)


def dependencies():
    for line in (ROOT/'requirements.txt').read_text().splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r'([A-Za-z0-9_-]+)==([^\s]+)',line)
        if not match or importlib.metadata.version(match[1]) != match[2]:
            raise ValueError('Installed dependencies differ from pinned requirements.')
    if sys.version_info[:2] != (3,13):
        raise ValueError('Expected Python 3.13.')


def validate_db(db):
    import operations
    check_file(db)
    for suffix in ('-wal','-shm','-journal'):
        side = Path(str(db)+suffix)
        if side.exists() or side.is_symlink():
            check_file(side)
    with contextlib.closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True,timeout=3)) as c:
        c.execute('PRAGMA query_only=ON')
        c.execute('PRAGMA trusted_schema=OFF')
        operations.validate(c)


def child(action, directory, port):
    # Child only. Never accept arbitrary database paths or inherit providers.
    if any(k.startswith(PROVIDER_PREFIXES) or k in ('OPENAI_API_KEY','ANTHROPIC_API_KEY') for k in os.environ) or os.environ.get('APP_ENV') != 'sandbox':
        raise ValueError('Unsafe inherited configuration.')
    dependencies()
    if action == 'dependencies':
        print('Pinned dependencies verified.')
        return
    directory = workspace()
    db = directory/'owner.sqlite3'
    credentials = directory/'demo-credentials.json'
    os.environ['COACH_DB'] = str(db)
    sys.path.insert(0,str(ROOT))
    import app as a
    import operations
    if action == 'initialize':
        if db.exists() or db.is_symlink() or credentials.exists() or credentials.is_symlink():
            validate_db(db)
            if credentials.exists() or credentials.is_symlink():
                check_file(credentials)
            print('Existing synthetic demo retained; credentials are never regenerated automatically.')
            if not credentials.exists():
                print('No initial credential file remains. Use your saved passwords or the documented recovery procedure.')
            return
        os.umask(0o077)
        # Reserve the file before initialization so permissions never depend on SQLite defaults.
        fd = os.open(db,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        os.close(fd)
        generated = a.init(seed=True)
        if not generated:
            raise ValueError('Expected newly seeded synthetic accounts.')
        operations.safe_write(credentials,json.dumps(generated,indent=2).encode())
        validate_db(db)
        print('Private synthetic demo initialized; passwords saved locally, not printed.')
    elif action == 'serve':
        os.umask(0o077)
        validate_db(db)
        a.init(seed=False)
        import uvicorn
        uvicorn.run(a.app,host='127.0.0.1',port=port,access_log=False,proxy_headers=False,limit_concurrency=32,timeout_keep_alive=5)
    else:
        raise ValueError('Unknown internal action.')


def invoke(exe, args, root=ROOT):
    subprocess.run([exe,*args],cwd=root,env=clean_env(),check=True)


def receipt(directory, result):
    target = directory/'setup-status.json'
    if target.exists() or target.is_symlink():
        check_file(target)
    fd,tmp = tempfile.mkstemp(prefix='.coaching-',dir=directory)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as out:
            json.dump(result,out,indent=2);out.flush();os.fsync(out.fileno())
        os.replace(tmp,target)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def setup(exe, directory, verify=True):
    # Setup never starts a service, pushes Git, calls providers or deploys anything.
    result = {'time_utc':datetime.now(timezone.utc).isoformat(),'source_digest':source_digest(),
              'dependencies':'not_run','local_verification':'not_run','demo':'not_run','commercial_ready':False}
    with exclusive(directory):
        try:
            step='dependencies';result[step]='running'
            invoke(exe,['tools/turnkey.py','_dependencies']);result[step]='passed'
            if verify:
                step='local_verification';result[step]='running'
                invoke(exe,['tools/coachctl.py','verify']);result[step]='passed'
            step='demo';result[step]='running'
            invoke(exe,['tools/turnkey.py','_initialize']);result[step]='initialized_or_retained'
        except (OSError,subprocess.CalledProcessError):
            result[step]='failed'
            result['error']='A setup step failed; see the failing command. No commercial access enabled.'
            raise
        finally:
            receipt(directory,result)
    return result


def status(directory):
    path = directory/'setup-status.json'
    if not path.exists():
        return {'setup':'not_run','commercial_ready':False}
    check_file(path)
    result = json.loads(path.read_text())
    return result | {'source_matches':result.get('source_digest') == source_digest(), 'commercial_ready':False,
                     'external_gates':['live_provider_validation','independent_ai_safety','production_infrastructure','security_review','legal_and_insurance','owner_approval']}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['setup','serve','status','_dependencies','_initialize','_serve'])
    p.add_argument('--install',action='store_true',help='Authorize dependency installation into the project venv (setup only).')
    p.add_argument('--current-python',action='store_true',help='Use an already prepared Python 3.13 environment; no installation.')
    p.add_argument('--skip-verification',action='store_true',help='Prepare demo only; receipt explicitly records verification not run.')
    p.add_argument('--port',type=int,default=8000)
    args=p.parse_args()
    if not 1024<=args.port<=65535:p.error('Port must be 1024–65535.')
    if args.command!='setup' and (args.install or args.skip_verification):p.error('Setup flags apply only to setup.')
    try:
        os.umask(0o077)
        if args.command.startswith('_'):
            child(args.command[1:],None,args.port);return 0
        directory=workspace()
        if args.command=='status':
            print(json.dumps(status(directory),indent=2));return 0
        exe=interpreter(args.install,args.current_python)
        if args.command=='setup':
            result=setup(exe,directory,not args.skip_verification)
            print(json.dumps(result,indent=2));print('Open the demo credential file privately, then run the serve command. Do not paste passwords into Claude.')
        else:
            with exclusive(directory):
                print(f'Private synthetic demo: http://127.0.0.1:{args.port}. Stop with Ctrl+C.',flush=True)
                invoke(exe,['tools/turnkey.py','_serve','--port',str(args.port)])
        return 0
    except KeyboardInterrupt:
        return 130
    except (ValueError,OSError,RuntimeError,sqlite3.Error,subprocess.CalledProcessError,importlib.metadata.PackageNotFoundError):
        print('Turnkey operation failed. Check Python version, pinned dependencies, private files and the preceding command. No commercial release enabled.',file=sys.stderr)
        return 1


if __name__=='__main__':raise SystemExit(main())
