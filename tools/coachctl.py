"""Credential-free verification for Claude Code or a terminal."""
import argparse, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
COMPONENTS=('test_release_version.py','test_release_planning_budget.py','test_release_owner_priorities.py','test_release_connector_protocol.py','test_release_connector_store.py','test_release_development_shared.py','test_release_demo_membership_contract.py','test_release_goal_progress_contract.py','test_release_goal_read_store.py','test_release_privacy_export_store.py','test_release_engagement_store.py','test_release_memory_store.py','test_release_quota_concurrency.py','test_release_privacy_scope.py','test_release_booked_privacy.py','test_release_database_runtime.py','test_release_verification_plan.py','test_release_planning_context.py','test_release_resume_budget.py','test_release_direct_checkin.py','test_release_shared_personalization.py','test_release_daily_priority.py','test_release_learning_plan.py','test_release_progress_insights.py','test_release_adaptive_coaching.py','test_release_coaching_outcomes.py','test_release_coaching_feedback.py','test_release_feedback_adaptation.py','test_release_tactic_feedback.py','test_release_feedback_isolation.py','test_release_feedback_schema.py','test_release_feedback_ownership.py','test_release_feedback_legacy_integrity.py','test_release_feedback_shared_store.py','test_v46_planning_response.py')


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


def verification_steps(command, root=ROOT):
    def py(*args):return [sys.executable,*args]
    voice=['node','--test','tests/test_voice.js']
    if command=='skills':return [py('tools/check_skills.py')]
    if command=='voice':return [voice]
    if command=='components':
        paths=['tests/'+name for name in COMPONENTS]
        if not all((root/path).is_file() for path in paths):raise RuntimeError('Component suite is incomplete.')
        return [py('-m','pytest','-q',*paths),voice]
    if command=='browser':return [py('smoke_local.py','--browser')]
    if command not in ('quick','verify'):raise ValueError('Unknown verification command.')
    steps=[py('tools/check_skills.py'),py('-m','pytest','-q',*(quick_tests(root) if command=='quick' else [])),voice,py('companion_eval.py'),py('tools/postgres_rehearsal.py','check')]
    if command=='verify':steps.append(py('smoke_local.py'))
    return steps


def run(command, port=8000):
    env={k:v for k,v in os.environ.items() if not k.startswith(('STRIPE_','COMPANION_','EMAIL_','RESEND_','ONBOARDING_','COACH_')) and k not in ('APP_ENV','OPENAI_API_KEY','ANTHROPIC_API_KEY','PYTHONPATH','PYTHONHOME')}
    env['APP_ENV']='sandbox'
    if command=='demo':
        # Keep the founder demo separate from ordinary sandbox, test and recovery databases.
        env['COACH_DB']=str(ROOT/'data'/'owner-demo.sqlite3')
        print(f'Private synthetic demo: http://127.0.0.1:{port}. Stop with Ctrl+C.',flush=True)
        subprocess.run([sys.executable,'app.py','run','--port',str(port)],cwd=ROOT,env=env,check=True)
        return
    steps=verification_steps(command)
    if any(step[0]=='node' for step in steps):
        if not shutil.which('node',path=env.get('PATH')):raise SystemExit('Node.js 22+ is required for voice regression; install it before verification.')
        version=subprocess.run(['node','--version'],cwd=ROOT,env=env,check=True,capture_output=True,text=True).stdout.strip()
        match=re.fullmatch(r'v(\d+)\.\d+\.\d+(?:[-+].*)?',version)
        if not match or int(match[1])<22:raise SystemExit('Node.js 22+ is required for voice regression.')
    with tempfile.TemporaryDirectory(prefix='coachctl-') as tmp:
        env['COACH_DB']=str(Path(tmp)/'synthetic.sqlite3')
        for step in steps:
            print('+ '+('python' if step[0]==sys.executable else step[0])+' '+' '.join(step[1:]),flush=True)
            subprocess.run(step,cwd=ROOT,env=env,check=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=['skills','quick','verify','browser','demo','components','voice']);p.add_argument('--port',type=int,default=8000);args=p.parse_args();run(args.command,args.port)
