"""Credential-free verification for Claude Code or a terminal."""
import argparse, os, subprocess, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def run(command, port=8000):
    env={k:v for k,v in os.environ.items() if not k.startswith(('STRIPE_','COMPANION_','EMAIL_','RESEND_','ONBOARDING_','COACH_')) and k not in ('APP_ENV','OPENAI_API_KEY','ANTHROPIC_API_KEY')}
    env['APP_ENV']='sandbox'
    if command=='demo':
        # Keep the founder demo separate from ordinary sandbox, test and recovery databases.
        env['COACH_DB']=str(ROOT/'data'/'owner-demo.sqlite3')
        print(f'Private synthetic demo: http://127.0.0.1:{port}. Stop with Ctrl+C.',flush=True)
        subprocess.run([sys.executable,'app.py','run','--port',str(port)],cwd=ROOT,env=env,check=True)
        return
    with tempfile.TemporaryDirectory(prefix='coachctl-') as tmp:
        env['COACH_DB']=str(Path(tmp)/'synthetic.sqlite3')
        steps={'skills':[['tools/check_skills.py']], 'quick':[['tools/check_skills.py'],['-m','pytest','-q','tests/test_v22.py','tests/test_v23.py','tests/test_v24.py','tests/test_v25.py','tests/test_v26.py','tests/test_v27.py','tests/test_v28.py','tests/test_v29.py','tests/test_v30.py'],['companion_eval.py'],['tools/postgres_rehearsal.py','check']], 'verify':[['tools/check_skills.py'],['-m','pytest','-q'],['companion_eval.py'],['tools/postgres_rehearsal.py','check'],['smoke_local.py']], 'browser':[['smoke_local.py','--browser']]}[command]
        for step in steps:
            print('+ python '+' '.join(step),flush=True)
            subprocess.run([sys.executable,*step],cwd=ROOT,env=env,check=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=['skills','quick','verify','browser','demo']);p.add_argument('--port',type=int,default=8000);args=p.parse_args();run(args.command,args.port)
