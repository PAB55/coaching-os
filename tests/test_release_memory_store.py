import sqlite3
import pytest
import memory_store as m


class Store:
    def __init__(self, c): self.c = c
    def execute(self, key, *params): return self.c.execute(SQL[key], params)
    def one(self, key, *params): return self.execute(key, *params).fetchone()


SQL = m.SQL | {
    'privacy_bookmarks': 'DELETE FROM companion_bookmarks WHERE user_id=?',
    'privacy_memory': 'DELETE FROM companion_memory WHERE user_id=?',
    'privacy_preferences': 'DELETE FROM companion_preferences WHERE user_id=?',
    'progress_owned_goal': 'SELECT id FROM companion_goals WHERE user_id=? AND id=?',
}


@pytest.fixture
def db():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    c.executescript('''
    CREATE TABLE users(id INTEGER PRIMARY KEY);
    CREATE TABLE companion_goals(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id));
    CREATE TABLE companion_memory(user_id INTEGER PRIMARY KEY REFERENCES users(id),enabled INTEGER NOT NULL CHECK(enabled IN(0,1)),nonce TEXT NOT NULL,goal_id INTEGER REFERENCES companion_goals(id) ON DELETE SET NULL,intent TEXT,updated INTEGER);
    CREATE TABLE companion_provider_usage(user_id INTEGER NOT NULL REFERENCES users(id),day TEXT NOT NULL,count INTEGER NOT NULL,PRIMARY KEY(user_id,day));
    CREATE TABLE companion_preferences(user_id INTEGER PRIMARY KEY REFERENCES users(id),tone TEXT NOT NULL,detail TEXT NOT NULL,format TEXT NOT NULL,accountability TEXT NOT NULL);
    CREATE TABLE companion_bookmarks(user_id INTEGER NOT NULL REFERENCES users(id),goal_id INTEGER NOT NULL REFERENCES companion_goals(id) ON DELETE CASCADE,focus TEXT NOT NULL CHECK(focus IN ('next','breakdown','options','progress','week','stuck')),updated INTEGER NOT NULL,PRIMARY KEY(user_id,goal_id));
    INSERT INTO users VALUES(1),(2);
    INSERT INTO companion_goals VALUES(10,1),(20,2);
    ''')
    yield c
    c.close()


def test_opt_in_and_scope(db):
    s=Store(db)
    with db:
        m.set_memory(s,1,False)
        assert not m.remember(s,1,10,'next',100)
        m.set_memory(s,1,True)
        assert not m.remember(s,1,20,'next',100)
        assert m.remember(s,1,10,'next',100)
        assert s.one('memory_read',1)['goal_id']==10
        m.set_memory(s,1,False)
        assert s.one('memory_read',1)['goal_id'] is None


def test_preferences_rotate_without_erasing_memory(db):
    s=Store(db)
    with db:
        m.set_memory(s,1,True)
        m.remember(s,1,10,'next',100)
        old=s.one('memory_read',1)['nonce']
        m.save_preferences(s,1,('warm','brief','example','gentle'))
        current=s.one('memory_read',1)
        assert current['nonce']!=old and current['goal_id']==10
        assert s.one('memory_preferences_read',1)['tone']=='warm'
        m.clear_preferences(s,1)
        assert s.one('memory_preferences_read',1) is None
        assert s.one('memory_read',1)['nonce']!=current['nonce']


def test_bookmark_scope_and_clear(db):
    s=Store(db)
    with db:
        m.set_memory(s,1,True)
        old=s.one('memory_read',1)['nonce']
        with pytest.raises(LookupError):m.save_bookmark(s,1,20,'next',100)
        m.save_bookmark(s,1,10,'week',100)
        m.save_bookmark(s,2,20,'next',100)
        assert s.one('memory_bookmark_entries',1,100)['focus']=='week'
        assert s.one('memory_read',1)['nonce']!=old
        m.delete_bookmark(s,1,20)
        assert s.one('memory_bookmark_entries',2,100)
        m.forget(s,1)
        assert s.one('memory_bookmark_entries',1,0) is None
        assert s.one('memory_read',1) is None
        assert s.one('memory_bookmark_entries',2,0)


def test_quota_and_ticket_rotation(db):
    s=Store(db)
    with db:
        first=m.reserve(s,1,'day',3,2)
        second=m.reserve(s,1,'day',3,2)
        assert first and second and first!=second
        assert m.reserve(s,1,'day',3,2) is None
        assert s.one('memory_read',1)['nonce']==second
        assert m.reserve(s,2,'day',3,2)
        assert m.reserve(s,2,'day',3,2) is None
        assert s.one('memory_global_usage','day')['n']==3
        m.forget(s,1)
        assert s.one('memory_global_usage','day')['n']==3


def test_reservation_rollback(db):
    s=Store(db)
    with db:m.set_memory(s,1,True)
    old=s.one('memory_read',1)['nonce']
    with pytest.raises(RuntimeError):
        with db:
            assert m.reserve(s,1,'day',3,2)
            raise RuntimeError('rollback')
    assert s.one('memory_global_usage','day')['n']==0
    assert s.one('memory_read',1)['nonce']==old


def test_expiry_and_goal_deletion(db):
    s=Store(db)
    with db:
        m.set_memory(s,1,True)
        m.remember(s,1,10,'next',100)
        m.save_bookmark(s,1,10,'next',100)
        s.execute('memory_prune',101)
        s.execute('memory_bookmark_prune',101)
        assert s.one('memory_read',1)['goal_id'] is None
        assert not s.one('memory_bookmark_entries',1,0)
        m.save_bookmark(s,1,10,'next',200)
        db.execute('DELETE FROM companion_goals WHERE id=10')
        assert not s.one('memory_bookmark_entries',1,0)


@pytest.mark.parametrize('global_limit,user_limit', [(0,2),(3,0),(-1,2),(3,-1),(True,2),(3,True),(3,1.5),(None,2)])
def test_invalid_quota_is_side_effect_free(db,global_limit,user_limit):
    s=Store(db)
    with db:
        assert m.reserve(s,1,'day',global_limit,user_limit) is None
    assert s.one('memory_global_usage','day')['n']==0
    assert s.one('memory_read',1) is None


def test_disabled_quota_does_not_rotate_existing_ticket(db):
    s=Store(db)
    with db:
        ticket=m.reserve(s,1,'day',3,2)
        assert ticket
        assert m.reserve(s,1,'day',3,0) is None
    assert s.one('memory_global_usage','day')['n']==1
    assert s.one('memory_read',1)['nonce']==ticket
