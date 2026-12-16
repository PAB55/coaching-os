"""File-backed quota transaction tests; no provider or external database."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import sqlite3

import pytest
from database_runtime import sqlite_scope
import memory_store as memory


class Store:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, key, *args):
        return self.connection.execute(memory.SQL[key], args)

    def one(self, key, *args):
        return self.execute(key, *args).fetchone()


@pytest.fixture
def database(tmp_path):
    path = tmp_path / 'quota.sqlite3'
    with sqlite_scope(path) as c:
        c.executescript('''
        CREATE TABLE users(id INTEGER PRIMARY KEY);
        CREATE TABLE companion_provider_usage(user_id INTEGER REFERENCES users(id), day TEXT NOT NULL, count INTEGER NOT NULL, PRIMARY KEY(user_id,day));
        CREATE TABLE companion_memory(user_id INTEGER PRIMARY KEY REFERENCES users(id), enabled INTEGER NOT NULL, nonce TEXT NOT NULL, goal_id INTEGER, intent TEXT, updated INTEGER);
        INSERT INTO users VALUES(1),(2),(3),(4);
        ''')
    return path


@pytest.mark.parametrize('users,global_limit,user_limit,expected', [
    ((1,2,3,4),2,4,2),
    ((1,1,1,1),4,2,2),
    ((1,1,2,2),3,1,2),
])
def test_competing_reservations(database,users,global_limit,user_limit,expected):
    gate = Barrier(len(users))

    def reserve(uid):
        gate.wait(timeout=5)
        with sqlite_scope(database,'write') as c:
            return uid,memory.reserve(Store(c),uid,'day',global_limit,user_limit)

    with ThreadPoolExecutor(len(users)) as pool:
        results = list(pool.map(reserve,users))
    accepted = [(uid,ticket) for uid,ticket in results if ticket]
    assert len(accepted)==expected
    assert len({ticket for _,ticket in accepted})==expected
    with sqlite_scope(database,'snapshot') as c:
        store = Store(c)
        assert store.one('memory_global_usage','day')['n']==expected
        for uid in set(users):
            tickets = {ticket for owner,ticket in accepted if owner==uid}
            usage = store.one('memory_user_usage','day',uid)
            state = store.one('memory_read',uid)
            if tickets:
                assert usage['count']==len(tickets)<=user_limit
                assert state['nonce'] in tickets
            else:
                assert usage is None and state is None


def test_ticket_failure_rolls_back_usage(database):
    with sqlite_scope(database,'write') as c:
        first = memory.reserve(Store(c),1,'day',4,4)
        c.execute("CREATE TRIGGER fail_ticket BEFORE UPDATE OF nonce ON companion_memory BEGIN SELECT RAISE(ABORT,'ticket refusal'); END")
    with pytest.raises(sqlite3.IntegrityError,match='ticket refusal'):
        with sqlite_scope(database,'write') as c:
            memory.reserve(Store(c),1,'day',4,4)
    with sqlite_scope(database,'snapshot') as c:
        store = Store(c)
        assert store.one('memory_global_usage','day')['n']==1
        assert store.one('memory_read',1)['nonce']==first


@pytest.mark.parametrize('limits',[(0,2),(3,0),(-1,2),(3,-1),(True,2),(3,True),(3,1.5),(None,2)])
def test_disabled_or_invalid_limits(database,limits):
    with sqlite_scope(database,'write') as c:
        assert memory.reserve(Store(c),1,'day',*limits) is None
    with sqlite_scope(database,'snapshot') as c:
        store = Store(c)
        assert store.one('memory_global_usage','day')['n']==0
        assert store.one('memory_read',1) is None
