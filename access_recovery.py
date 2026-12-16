"""Shared synthetic client access-code transactions; no email or external identity."""
import secrets
from fastapi import HTTPException
import session_store as sessions

TTL = 1800
WINDOW = 300
LIMIT = 12


def allow_attempt(store, now):
    # One bounded budget for the loopback sandbox, never attacker-controlled keys.
    key = 'access-redeem'
    store.execute('access_rate', key, now // WINDOW)
    return store.one('access_rate_read', key)['count'] <= LIMIT


def invalidate(store, uid):
    store.execute('access_invalidate', uid)


def issue(store, uid, now):
    # Owner authorization belongs to the caller, under the same writer transaction.
    if not store.one('access_client', uid):
        raise HTTPException(403, 'Client required.')
    token = secrets.token_urlsafe(32)
    invalidate(store, uid)
    store.execute('access_insert', sessions.digest(token), uid, now + TTL)
    return token


def change_password(store, uid, password_hash):
    # Caller verifies current credentials or consumes a valid reset code.
    if store.execute('access_password', password_hash, uid).rowcount != 1:
        raise HTTPException(403, 'Client required.')
    invalidate(store, uid)
    sessions.revoke_user(store, uid)
    store.execute('privacy_connector', uid)


def redeem(store, code, password, hash_password, now):
    # Return a uniform failure for malformed, expired, used and nonexistent codes.
    if not isinstance(code, str) or not isinstance(password, str) or not 12 <= len(password) <= 128:
        return False
    digest = sessions.digest(code.strip())
    if digest is None:
        return False
    row = store.one('access_valid', digest, now)
    if not row:
        return False
    if store.execute('access_claim', digest, now).rowcount != 1:
        return False
    # Failure anywhere after claim must abort the caller-owned writer transaction.
    uid = row['user_id']
    change_password(store, uid, hash_password(password))
    store.execute('audit', None, 'access_code_redeemed', str(uid))
    return True
