"""Offline fallback must exercise voice tests and fail closed on missing prerequisites."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('coachctl_test',ROOT/'tools/coachctl.py')
ctl=importlib.util.module_from_spec(spec);spec.loader.exec_module(ctl)


def test_full_and_quick_include_voice(tmp_path):
    (tmp_path/'tests').mkdir();(tmp_path/'tests/test_v39.py').touch()
    for command in ('quick','verify'):
        steps=ctl.verification_steps(command,tmp_path)
        assert steps.count(['node','--test','tests/test_voice.js'])==1
        assert [sys.executable,'tools/postgres_rehearsal.py','check'] in steps
    assert [sys.executable,'smoke_local.py'] in ctl.verification_steps('verify',tmp_path)
    assert ctl.verification_steps('voice')==[['node','--test','tests/test_voice.js']]


def test_components_reject_incomplete_suite(tmp_path):
    folder=tmp_path/'tests';folder.mkdir()
    with pytest.raises(RuntimeError,match='incomplete'):ctl.verification_steps('components',tmp_path)
    for name in ctl.COMPONENTS:(folder/name).touch()
    steps=ctl.verification_steps('components',tmp_path)
    assert steps[0]==[sys.executable,'-m','pytest','-q',*['tests/'+name for name in ctl.COMPONENTS]]
    assert steps[1]==['node','--test','tests/test_voice.js']


def test_missing_node_fails_before_running_tests(monkeypatch):
    monkeypatch.setattr(ctl.shutil,'which',lambda *a,**kw:None)
    monkeypatch.setattr(ctl.subprocess,'run',lambda *a,**kw:pytest.fail('unexpected subprocess'))
    with pytest.raises(SystemExit,match='Node.js 22'):ctl.run('voice')


def test_old_node_refused(monkeypatch):
    monkeypatch.setattr(ctl.shutil,'which',lambda *a,**kw:'/fixture/node')
    calls=[]
    def run(args,**kw):
        calls.append(args);return SimpleNamespace(stdout='v20.0.0\n')
    monkeypatch.setattr(ctl.subprocess,'run',run)
    with pytest.raises(SystemExit,match='Node.js 22'):ctl.run('voice')
    assert calls==[['node','--version']]


def test_voice_uses_clean_environment(monkeypatch):
    monkeypatch.setenv('COMPANION_OPENAI_API_KEY','fixture')
    monkeypatch.setenv('COACH_DB','do-not-touch.sqlite3')
    monkeypatch.setattr(ctl.shutil,'which',lambda *a,**kw:'/fixture/node')
    calls=[]
    def run(args,**kw):
        calls.append((args,kw['env'].copy()));return SimpleNamespace(stdout='v22.16.0\n')
    monkeypatch.setattr(ctl.subprocess,'run',run)
    ctl.run('voice')
    assert [args for args,_ in calls]==[['node','--version'],['node','--test','tests/test_voice.js']]
    assert all('COMPANION_OPENAI_API_KEY' not in env for _,env in calls)
    assert calls[-1][1]['COACH_DB']!='do-not-touch.sqlite3'
