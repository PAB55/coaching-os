"""Shared local session lifecycle; callers own authentication and transactions.

The existing HTTP runtime remains loopback-only SQLite. No remote cookie policy,
identity provider, production authorization or network exposure is enabled.
"""
import hashlib
import re
import secrets
import time

TTL = 8 * 3600
TOKEN = re.compile(r'[A-Za-z0-9_-]{43}')


def digest(token):
    if not isinstance(token, str) or TOKEN.fullmatch(token) is None:
        return None
    return hashlib.sha256(token.encode('ascii')).hexdigest()


def identity(store, token, now=None):
    key = digest(token)
    if key is None:
        return None
    return store.one('session_identity', key, int(time.time()) if now is None else now)


def revoke(store, token):
    key = digest(token)
    if key is not None:
        store.execute('session_delete', key)


def revoke_user(store, uid):
    store.execute('session_delete_user', uid)


def issue(store, uid, previous='', now=None):
    """Only call after successful password/MFA validation under a writer lock.

    Rotate the browser's previous token, without logging out other devices.
    Failure to insert must roll back revocation in the caller's transaction.
    """
    token = secrets.token_urlsafe(32)
    revoke(store, previous)
    store.execute('session_insert', digest(token), uid, secrets.token_urlsafe(24),
                  (int(time.time()) if now is None else now) + TTL)
    return token
