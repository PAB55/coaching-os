from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
import sqlite3
import pytest
from database_runtime import sqlite_scope, postgres_rehearsal_scope


@pytest.fixture
def db(tmp_path):
    path = tmp_path/'nested'/'fixture.sqlite3'
    with sqlite_scope(path) as c:
        c.executescript('CREATE TABLE parent(id INTEGER PRIMARY KEY); CREATE TABLE child(id INTEGER REFERENCES parent(id)); INSERT INTO parent VALUES(1);')
    return path


def test_legacy_autocommit_and_rows(db):
    with sqlite_scope(db) as c:
        assert c.row_factory is sqlite3.Row
        assert c.execute('PRAGMA foreign_keys').fetchone()[0] == 1
        c.execute('INSERT INTO parent VALUES(2)')
        assert not c.in_transaction
    with pytest.raises(sqlite3.ProgrammingError): c.execute('SELECT 1')
    with sqlite_scope(db) as c: assert c.execute('SELECT count(*) AS n FROM parent').fetchone()['n'] == 2


def test_writer_commit_and_rollback(db):
    with sqlite_scope(db,'write') as c:
        assert c.in_transaction
        c.execute('INSERT INTO parent VALUES(2)')
    with pytest.raises(RuntimeError):
        with sqlite_scope(db,'write') as c:
            c.execute('INSERT INTO parent VALUES(3)')
            raise RuntimeError('rollback')
    with sqlite_scope(db) as c: assert [r[0] for r in c.execute('SELECT id FROM parent ORDER BY id')] == [1,2]


def test_foreign_key_enforced(db):
    with pytest.raises(sqlite3.IntegrityError):
        with sqlite_scope(db,'write') as c: c.execute('INSERT INTO child VALUES(99)')
    with sqlite_scope(db) as c: assert c.execute('SELECT count(*) FROM child').fetchone()[0] == 0


def test_snapshot_is_read_only(db):
    with sqlite_scope(db,'snapshot') as c:
        assert c.in_transaction and c.execute('PRAGMA query_only').fetchone()[0] == 1
        with pytest.raises(sqlite3.OperationalError): c.execute('INSERT INTO parent VALUES(2)')
    with sqlite_scope(db) as c: assert c.execute('SELECT count(*) FROM parent').fetchone()[0] == 1


def test_missing_snapshot_and_invalid_mode(tmp_path):
    path = tmp_path/'missing'/'fixture.sqlite3'
    with pytest.raises(sqlite3.OperationalError):
        with sqlite_scope(path,'snapshot'): pass
    with pytest.raises(ValueError):
        with sqlite_scope(path,'production'): pass
    assert not path.parent.exists()


def test_competing_writers_serialize(db):
    barrier = Barrier(2)
    def writer(_):
        barrier.wait(timeout=5)
        with sqlite_scope(db,'write') as c:
            n = c.execute('SELECT MAX(id) FROM parent').fetchone()[0]+1
            c.execute('INSERT INTO parent VALUES(?)',(n,))
            return n
    with ThreadPoolExecutor(2) as pool: assert sorted(pool.map(writer,(0,1))) == [2,3]


class FakePG:
    def __init__(self, autocommit=True, status='IDLE'):
        self.autocommit = autocommit
        self.info = SimpleNamespace(transaction_status=SimpleNamespace(name=status))
        self.events = []
    @contextmanager
    def transaction(self):
        self.events.append('begin')
        try: yield
        except BaseException:
            self.events.append('rollback')
            raise
        else: self.events.append('commit')
    def execute(self, sql): self.events.append(sql)


def test_rehearsal_sequence_and_rollback():
    c = FakePG()
    with postgres_rehearsal_scope(c) as connection: assert connection is c
    assert c.events == ['begin','SET TRANSACTION ISOLATION LEVEL READ COMMITTED',"SET LOCAL lock_timeout = '5s'","SET LOCAL statement_timeout = '10s'",'SELECT pg_advisory_xact_lock(62829, 1)','commit']
    with pytest.raises(RuntimeError):
        with postgres_rehearsal_scope(c): raise RuntimeError('rollback')
    assert c.events[-1] == 'rollback'


@pytest.mark.parametrize('autocommit,status',[(False,'IDLE'),(True,'INTRANS'),(True,'INERROR')])
def test_rehearsal_refuses_nested_or_implicit_transaction(autocommit,status):
    c = FakePG(autocommit,status)
    with pytest.raises(ValueError):
        with postgres_rehearsal_scope(c): pass
    assert not c.events
