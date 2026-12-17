"""SQLite transaction contract with a minimal fixture and reviewed SQL subset."""
import sqlite3
import pytest
from fastapi import HTTPException
from demo_membership import start, cancel, PRICE, PERIOD

SQL = {
    'demo_client': "SELECT id FROM users WHERE id=? AND role='client' AND region='NY'",
    'demo_membership': 'SELECT * FROM companion_memberships WHERE user_id=?',
    'demo_insert': 'INSERT INTO companion_memberships(user_id,price,period_end,renew,cycle) VALUES(?,?,?,1,?) ON CONFLICT(user_id) DO NOTHING',
    'demo_advance': 'UPDATE companion_memberships SET price=?,period_end=?,renew=1,cycle=? WHERE user_id=? AND cycle=? AND period_end<=?',
    'demo_charge': 'INSERT INTO companion_charges(user_id,cycle,amount,created) VALUES(?,?,?,?)',
    'privacy_demo_renew': 'UPDATE companion_memberships SET renew=0 WHERE user_id=?',
    'membership_owned': 'SELECT * FROM stripe_membership_orders WHERE user_id=?',
    'profile_owned': 'SELECT * FROM profiles WHERE user_id=?',
    'membership_consent': 'SELECT 1 FROM companion_consents WHERE user_id=? AND version=?',
}


class Store:
    def __init__(self, db): self.db = db
    def execute(self, key, *args): return self.db.execute(SQL[key], args)
    def one(self, key, *args): return self.execute(key, *args).fetchone()


@pytest.fixture
def db():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    c.executescript('''
    CREATE TABLE users(id INTEGER PRIMARY KEY,role TEXT,region TEXT);
    CREATE TABLE profiles(user_id INTEGER PRIMARY KEY,appointment_status TEXT,version TEXT,approved INTEGER,confirmed INTEGER,ends TEXT);
    CREATE TABLE companion_consents(user_id INTEGER,version TEXT);
    CREATE TABLE stripe_membership_orders(user_id INTEGER);
    CREATE TABLE companion_memberships(user_id INTEGER PRIMARY KEY,price INTEGER,period_end INTEGER,renew INTEGER,cycle INTEGER);
    CREATE TABLE companion_charges(user_id INTEGER,cycle INTEGER,amount INTEGER,created INTEGER,PRIMARY KEY(user_id,cycle));
    INSERT INTO users VALUES(1,'client','NY'),(2,'client','NY');
    INSERT INTO profiles VALUES(1,'completed','p',1,1,'1970-01-01T00:00:00+00:00');
    INSERT INTO companion_consents VALUES(1,'c');
    ''')
    yield c
    c.close()


def activate(db, now=3000, cycle=None):
    return start(Store(db), 1, now, 'p', 'c', cycle)


def test_activation_and_duplicate(db):
    with db:
        assert activate(db)
        assert not activate(db)
    assert tuple(db.execute('SELECT price,period_end,renew,cycle FROM companion_memberships').fetchone()) == (PRICE,3000+PERIOD,1,1)
    assert db.execute('SELECT count(*) FROM companion_charges').fetchone()[0] == 1


def test_renewal_and_cancel(db):
    with db:
        assert activate(db)
        with pytest.raises(HTTPException) as exc: activate(db,3001,1)
        assert exc.value.status_code == 409
        assert activate(db,3000+PERIOD,1)
        with pytest.raises(HTTPException): activate(db,3000+2*PERIOD,1)
        cancel(Store(db),1)
        with pytest.raises(HTTPException): activate(db,3000+2*PERIOD,2)
    assert tuple(db.execute('SELECT renew,cycle FROM companion_memberships').fetchone()) == (0,2)
    assert db.execute('SELECT count(*) FROM companion_charges').fetchone()[0] == 2


@pytest.mark.parametrize('change', ["DELETE FROM companion_consents", "DELETE FROM profiles", "UPDATE profiles SET confirmed=0", "UPDATE users SET region='CA'", "INSERT INTO stripe_membership_orders VALUES(1)"])
def test_eligibility(db,change):
    with db:
        db.execute(change)
        with pytest.raises(HTTPException): activate(db)
    assert db.execute('SELECT count(*) FROM companion_charges').fetchone()[0] == 0


def test_charge_failure_rolls_back_membership(db):
    with db:
        db.execute('INSERT INTO companion_charges VALUES(1,1,2900,1)')
    with pytest.raises(sqlite3.IntegrityError):
        with db: activate(db)
    assert db.execute('SELECT count(*) FROM companion_memberships').fetchone()[0] == 0


def test_explicit_resubscribe_after_cancellation(db):
    with db:
        assert activate(db)
        cancel(Store(db),1)
        assert not activate(db,3001)
        assert activate(db,3000+PERIOD)
    assert tuple(db.execute('SELECT renew,cycle FROM companion_memberships').fetchone()) == (1,2)
