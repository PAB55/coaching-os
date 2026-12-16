"""Feedback DDL constraints on disposable SQLite; no full app or providers."""
from pathlib import Path
import sqlite3
import pytest

ROOT = Path(__file__).resolve().parents[1]
DAY = '2030-01-03'

@pytest.fixture
def db():
    c = sqlite3.connect(':memory:')
    c.execute('PRAGMA foreign_keys=ON')
    for filename, names in [('schema.sql', ('users',)), ('companion.sql', ('companion_goals',)),
                            ('engagement.sql', ('companion_checkins', 'companion_coaching_feedback'))]:
        for name in names:
            ddl = [line for line in (ROOT/filename).read_text().splitlines()
                   if line.startswith('CREATE TABLE IF NOT EXISTS '+name+'(')]
            assert len(ddl) == 1
            c.execute(ddl[0])
    for uid in (1, 2):
        c.execute('INSERT INTO users(id,email,name,password,role) VALUES(?,?,?,?,?)',
                  (uid, f'fixture{uid}@example.test', 'Fixture', 'not-a-login', 'client'))
        c.execute('INSERT INTO companion_goals(id,user_id,domain,days,minutes,created,due) VALUES(?,?,?,?,?,?,?)',
                  (uid*10, uid, 'career', 30, 15, '2030-01-01', '2030-01-31'))
        c.execute('INSERT INTO companion_checkins VALUES(?,?,?,?,?,?)', (uid, DAY, 15, 0, 'planned', 'time'))
    c.commit()
    yield c
    c.close()


def record(c, uid=1, day=DAY, gid=10, blocker='time', rating='helpful', tactic='primary_v1'):
    c.execute('INSERT INTO companion_coaching_feedback(user_id,day,goal_id,blocker,rating,token,tactic) VALUES(?,?,?,?,?,?,?)',
              (uid, day, gid, blocker, rating, 'synthetic', tactic))


def test_daily_uniqueness_and_default_attribution(db):
    db.execute('INSERT INTO companion_coaching_feedback(user_id,day,goal_id,blocker,rating,token) VALUES(?,?,?,?,?,?)',
               (1, DAY, 10, 'time', 'helpful', 'synthetic'))
    assert db.execute('SELECT tactic FROM companion_coaching_feedback').fetchone() == ('unspecified',)
    with pytest.raises(sqlite3.IntegrityError):
        record(db)
    record(db, uid=2, gid=20)
    assert db.execute('SELECT count(*) FROM companion_coaching_feedback').fetchone() == (2,)


@pytest.mark.parametrize('change', [{'rating':'invalid'}, {'blocker':'invalid'}, {'tactic':'invalid'},
                                    {'day':'2030-01-04'}, {'gid':999}])
def test_feedback_constraint_rejects_invalid_row(db, change):
    with pytest.raises(sqlite3.IntegrityError):
        record(db, **change)
    assert db.execute('SELECT count(*) FROM companion_coaching_feedback').fetchone() == (0,)


@pytest.mark.parametrize('parent', ['checkin', 'goal'])
def test_feedback_cascade_scoped_and_rollback(db, parent):
    record(db); record(db, uid=2, gid=20); db.commit()
    def remove():
        if parent == 'checkin':
            db.execute('DELETE FROM companion_checkins WHERE user_id=? AND day=?', (1, DAY))
        else:
            db.execute('DELETE FROM companion_goals WHERE id=? AND user_id=?', (10, 1))
    with pytest.raises(RuntimeError, match='rollback'):
        with db:
            remove()
            assert db.execute('SELECT user_id FROM companion_coaching_feedback').fetchall() == [(2,)]
            raise RuntimeError('rollback')
    assert db.execute('SELECT user_id FROM companion_coaching_feedback ORDER BY user_id').fetchall() == [(1,), (2,)]
    with db:
        remove()
    assert db.execute('SELECT user_id FROM companion_coaching_feedback').fetchall() == [(2,)]
