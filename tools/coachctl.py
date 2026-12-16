"""Credential-free verification for Claude Code or a terminal."""
import argparse, os, re, subprocess, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def quick_tests(root=ROOT):
    # Include every versioned test from V22 onward, including suffixed modules.
    paths = []
    for path in (root / 'tests').glob('test_*.py'):
        match = re.fullmatch(r'test_v(\d+)(?:_.*)?\.py', path.name)
        if (match and int(match[1]) >= 22) or path.name.startswith('test_release_'):
            paths.append(path.relative_to(root).as_posix())
    if not paths:
        raise RuntimeError('No recent versioned tests found.')
    return sorted(paths)
def run(command, port=8000):
    env={k:v for k,v in os.environ.items() if not k.startswith(('STRIPE_','COMPANION_','EMAIL_','RESEND_','ONBOARDING_','COACH_')) and k not in ('APP_ENV','OPENAI_API_KEY','ANTHROPIC_API_KEY','PYTHONPATH','PYTHONHOME')}
    env['APP_ENV']='sandbox'
    if command=='demo':
        # Keep the founder demo separate from ordinary sandbox, test and recovery databases.
        env['COACH_DB']=str(ROOT/'data'/'owner-demo.sqlite3')
        print(f'Private synthetic demo: http://127.0.0.1:{port}. Stop with Ctrl+C.',flush=True)
        subprocess.run([sys.executable,'app.py','run','--port',str(port)],cwd=ROOT,env=env,check=True)
        return
    with tempfile.TemporaryDirectory(prefix='coachctl-') as tmp:
        env['COACH_DB']=str(Path(tmp)/'synthetic.sqlite3')
        steps={'skills':[['tools/check_skills.py']], 'quick':[['tools/check_skills.py'],['-m','pytest','-q',*(quick_tests() if command=='quick' else [])],['companion_eval.py'],['tools/postgres_rehearsal.py','check']], 'verify':[['tools/check_skills.py'],['-m','pytest','-q'],['companion_eval.py'],['tools/postgres_rehearsal.py','check'],['smoke_local.py']], 'browser':[['smoke_local.py','--browser']]}[command]
        for step in steps:
            print('+ python '+' '.join(step),flush=True)
            subprocess.run([sys.executable,*step],cwd=ROOT,env=env,check=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=['skills','quick','verify','browser','demo']);p.add_argument('--port',type=int,default=8000);args=p.parse_args();run(args.command,args.port)
