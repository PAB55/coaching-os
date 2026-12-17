"""Explicit database scopes; SQLite runtime and isolated PostgreSQL rehearsal only."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3


@contextmanager
def sqlite_scope(path, mode='autocommit'):
    """Own a connection for exactly one scope; no automatic backend selection.

    Autocommit preserves the legacy schema/bootstrap and read behavior. Snapshot
    is an opt-in read-only transaction, not a silent change to existing routes.
    """
    if mode not in ('autocommit', 'write', 'snapshot'):
        raise ValueError('Unknown SQLite scope.')
    path = Path(path)
    if mode == 'snapshot':
        c = sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=10, isolation_level=None)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(path, timeout=10, isolation_level=None)
    try:
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')
        c.execute('PRAGMA busy_timeout=10000')
        if mode == 'write':
            c.execute('BEGIN IMMEDIATE')
        elif mode == 'snapshot':
            c.execute('PRAGMA query_only=ON')
            c.execute('BEGIN')
        yield c
        if mode != 'autocommit':
            c.commit()
    except BaseException:
        if c.in_transaction:
            c.rollback()
        raise
    finally:
        c.close()


@contextmanager
def postgres_rehearsal_scope(connection):
    """Borrow an idle, autocommit fixture connection; never create a connection."""
    if connection.autocommit is not True or connection.info.transaction_status.name != 'IDLE':
        raise ValueError('An idle autocommit rehearsal connection is required.')
    with connection.transaction():
        connection.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
        connection.execute("SET LOCAL lock_timeout = '5s'")
        connection.execute("SET LOCAL statement_timeout = '10s'")
        connection.execute('SELECT pg_advisory_xact_lock(62829, 1)')
        yield connection


@contextmanager
def postgres_rehearsal_snapshot(connection):
    """Borrow an idle fixture connection for an isolated read-only export."""
    if connection.autocommit is not True or connection.info.transaction_status.name != 'IDLE':
        raise ValueError('An idle autocommit rehearsal connection is required.')
    with connection.transaction():
        connection.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        connection.execute("SET LOCAL lock_timeout = '5s'")
        connection.execute("SET LOCAL statement_timeout = '10s'")
        yield connection
