"""Offline regression guards for the disposable PostgreSQL rehearsal and quick suite."""
import importlib.util
from pathlib import Path
import re

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('coachctl_release_guard', ROOT / 'tools/coachctl.py')
coachctl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(coachctl)


def test_rehearsal_table_count_matches_generated_ddl():
    ddl = (ROOT / 'deploy/postgres/schema.sql').read_text()
    rehearsal = (ROOT / 'deploy/postgres/rehearsal.sql').read_text()
    tables = re.findall(r'^CREATE TABLE ([a-z][a-z0-9_]*)\(', ddl, re.M)
    expected = re.findall(
        r"FROM pg_tables WHERE schemaname='coaching_rehearsal'\) <> (\d+) THEN",
        rehearsal,
    )
    assert tables and len(tables) == len(set(tables))
    assert expected == [str(len(tables))]


def test_quick_suite_includes_new_versions_and_suffixes(tmp_path):
    folder = tmp_path / 'tests'
    folder.mkdir()
    names = ('test_v21.py', 'test_v22.py', 'test_v38_ui.py', 'test_v39.py',
             'test_v100_new.py', 'test_version.py', 'test_workflows.py')
    for name in names:
        (folder / name).touch()
    assert coachctl.quick_tests(tmp_path) == sorted(
        'tests/' + name for name in names[1:5]
    )
    assert 'tests/test_v39.py' in coachctl.quick_tests()
    assert 'tests/test_v40_release_guard.py' in coachctl.quick_tests()


def test_quick_suite_refuses_empty_selection(tmp_path):
    with pytest.raises(RuntimeError, match='No recent versioned tests'):
        coachctl.quick_tests(tmp_path)
