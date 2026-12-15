"""Shared appointment booking logic; SQLite runtime, PostgreSQL rehearsal only."""
from contextlib import contextmanager
from datetime import datetime, timezone
from fastapi import HTTPException

# Placeholder conversion is limited to fixed, reviewed literals.
SQLITE = {
    'slot': 'SELECT * FROM slots WHERE id=?',
    'occupied': "SELECT 1 FROM appointments WHERE slot_id=? AND status!='cancelled'",
    'held': "SELECT 1 FROM stripe_intake_orders o JOIN slots s ON s.id=o.slot_id WHERE o.status='pending' AND s.starts<? AND s.ends>?",
    'overlap': "SELECT 1 FROM appointments a JOIN slots s ON s.id=a.slot_id WHERE a.status!='cancelled' AND s.starts<? AND s.ends>?",
    'agreement': 'SELECT 1 FROM acceptances WHERE user_id=? AND version=(SELECT MAX(version) FROM agreements)',
    'purchase': 'SELECT * FROM purchases WHERE id=?',
    'used': "SELECT COUNT(*) AS used FROM appointments WHERE purchase_id=? AND status!='cancelled'",
    'lead_booking': "SELECT 1 FROM appointments WHERE lead_id=? AND status='booked'",
    'insert': "INSERT INTO appointments(user_id,lead_id,slot_id,purchase_id,status) VALUES(?,?,?,?,'booked')",
    'outbox': "INSERT INTO outbox(recipient,kind,body,event_key,marketing) VALUES(?,?,?,?,?) ON CONFLICT(event_key) DO NOTHING",
    'lead_stage': "UPDATE leads SET stage='discovery_booked' WHERE id=?",
}
POSTGRES = {name: sql.replace('?', '%s') for name, sql in SQLITE.items()}
POSTGRES['insert'] += ' RETURNING id'

class BookingStore:
    def __init__(self, connection, dialect):
        if dialect not in ('sqlite', 'postgres-rehearsal'):
            raise ValueError('Unknown booking dialect.')
        self.connection = connection
        self.dialect = dialect
        self.statements = SQLITE if dialect == 'sqlite' else POSTGRES

    def execute(self, name, *params):
        return self.connection.execute(self.statements[name], params)

    def one(self, name, *params):
        return self.execute(name, *params).fetchone()

    def insert(self, *params):
        cursor = self.execute('insert', *params)
        return cursor.lastrowid if self.dialect == 'sqlite' else cursor.fetchone()['id']


def fail(status, message):
    raise HTTPException(status, message)


def book(store, slot_id, u=None, lead=None, purchase=None, now=None):
    """Shared business validation; caller owns transaction and authentication."""
    if (u is None) == (lead is None):
        fail(400, 'Exactly one booking participant is required.')
    now = datetime.now(timezone.utc) if now is None else now
    s = store.one('slot', slot_id)
    if not s:
        fail(404, 'Record not found.')
    if s['closed'] or s['starts'] <= now.isoformat():
        fail(409, 'Slot is closed or has passed.')
    if s['kind'] != ('session' if u else 'discovery'):
        fail(400, 'Wrong slot type.')
    if store.one('occupied', slot_id):
        fail(409, 'That slot is no longer available.')
    if store.one('held', s['ends'], s['starts']):
        fail(409, 'Slot held for test checkout.')
    if store.one('overlap', s['ends'], s['starts']):
        fail(409, 'Schedule conflict.')
    if u:
        if not store.one('agreement', u['id']):
            fail(403, 'Accept the current agreement first.')
        p = store.one('purchase', purchase)
        if not p:
            fail(404, 'Record not found.')
        used = store.one('used', purchase)['used']
        if p['user_id'] != u['id'] or p['status'] != 'paid' or p['credits'] <= used:
            fail(403, 'No available credits.')
    elif store.one('lead_booking', lead['id']):
        fail(409, 'Lead already has a booking.')
    aid = store.insert(u['id'] if u else None, lead['id'] if lead else None, slot_id, purchase)
    store.execute('outbox', (u or lead)['email'], 'appointment', 'A synthetic appointment was scheduled.', f'appointment:{aid}', 0)
    if lead:
        store.execute('lead_stage', lead['id'])
    return aid


@contextmanager
def postgres_transaction(connection):
    """Disposable rehearsal only; all participating writers use the same lock.

    READ COMMITTED lets a waiting writer observe the previous writer's commit.
    The coarse lock is a migration bridge, not a production concurrency design.
    """
    with connection.transaction():
        connection.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
        connection.execute("SET LOCAL lock_timeout = '5s'")
        connection.execute("SET LOCAL statement_timeout = '10s'")
        connection.execute('SELECT pg_advisory_xact_lock(62829, 1)')
        yield BookingStore(connection, 'postgres-rehearsal')
