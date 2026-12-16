"""One-time MFA consumption using the actual shared SQLite catalog."""
import base64
import hashlib
import sqlite3

import pytest

from booking_store import BookingStore
import mfa_store as m

SECRET = base64.b32encode(b'12345678901234567890').decode()


class StaleRead(BookingStore):
    def __init__(self, connection, row):
        super().__init__(connection, 'sqlite')
        self.row = row

    def one(self, name, *params):
        if name == 'mfa_read':
            return self.row
        return super().one(name, *params)


@pytest.fixture
def fixture():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    c.executescript('CREATE TABLE mfa(user_id INTEGER PRIMARY KEY,secret TEXT,active INTEGER,last_step INTEGER,created INTEGER); CREATE TABLE mfa_recovery(user_id INTEGER,digest TEXT,PRIMARY KEY(user_id,digest));')
    c.execute('INSERT INTO mfa VALUES(1,?,1,-1,1)', (SECRET,))
    c.execute('INSERT INTO mfa_recovery VALUES(1,?)', (hashlib.sha256(b'RECOVERY').hexdigest(),))
    c.commit()
    try:
        yield c, BookingStore(c, 'sqlite')
    finally:
        c.close()


def test_vector():
    assert m.otp(SECRET, 1) == '287082'


def test_one_time(fixture):
    c, store = fixture
    stale = store.one('mfa_read', 1)
    code = m.otp(SECRET, 100)
    assert m.check(store, 1, code, now=3000)
    assert not m.check(store, 1, code, now=3000)
    assert not m.check(StaleRead(c, stale), 1, code, now=3000)
    assert m.check(store, 1, m.otp(SECRET, 101), now=3030)


def test_recovery(fixture):
    c, store = fixture
    assert not m.check(store, 1, 'recovery', recovery=False, now=3000)
    assert m.check(store, 1, ' recovery ', now=3000)
    assert not m.check(store, 1, 'recovery', now=3000)


def test_changed_enrollment(fixture):
    c, store = fixture
    stale = store.one('mfa_read', 1)
    c.execute('UPDATE mfa SET created=2 WHERE user_id=1')
    assert not m.check(StaleRead(c, stale), 1, m.otp(SECRET, 100), now=3000)
    assert not m.check(StaleRead(c, stale), 1, 'recovery', now=3000)
    assert m.check(store, 1, 'recovery', now=3000)


def test_rollback(fixture):
    c, store = fixture
    with pytest.raises(RuntimeError):
        with c:
            assert m.check(store, 1, 'recovery', now=3000)
            raise RuntimeError()
    assert m.check(store, 1, 'recovery', now=3000)


@pytest.mark.parametrize('code', [None, 123, '', 'x'*65, '１２３４５６'])
def test_invalid(fixture, code):
    assert not m.check(fixture[1], 1, code, now=3000)
