"""Account security mutations; caller authenticates password and owns writer transaction."""
import base64
import hashlib
import secrets

from fastapi import HTTPException

import mfa_store as mfa
import session_store as sessions

SETUP_TTL = 600


def require_current(store, uid, token, now):
    row = sessions.identity(store, token, now=now)
    if not row or row['id'] != uid:
        raise HTTPException(401, 'Sign in required.')


def start(store, uid, token, now):
    require_current(store, uid, token, now)
    secret = base64.b32encode(secrets.token_bytes(20)).decode()
    if store.execute('mfa_start', uid, secret, now).rowcount != 1:
        raise HTTPException(409, 'Already enabled.')
    store.execute('mfa_recovery_clear', uid)
    store.execute('audit', uid, 'mfa_setup_started', str(uid))


def enable(store, uid, token, code, now):
    require_current(store, uid, token, now)
    row = store.one('mfa_read', uid)
    if not row or row['active'] or not 0 <= now-row['created'] <= SETUP_TTL:
        return None
    if not mfa.check(store, uid, code, recovery=False, now=now):
        return None
    if store.execute('mfa_enable', uid, row['secret'], row['created']).rowcount != 1:
        raise HTTPException(409, 'Enrollment changed; try again.')
    codes = [secrets.token_hex(12).upper() for _ in range(8)]
    store.execute('mfa_recovery_clear', uid)
    for value in codes:
        store.execute('mfa_recovery_add', uid, hashlib.sha256(value.encode()).hexdigest())
    store.execute('session_delete_others', uid, sessions.digest(token))
    store.execute('privacy_connector', uid)
    store.execute('audit', uid, 'mfa_enabled', str(uid))
    return codes


def revoke(store, uid, token, code, action, now):
    if action not in ('disable', 'revoke'):
        raise HTTPException(404, 'Unknown action.')
    require_current(store, uid, token, now)
    row = store.one('mfa_read', uid)
    if row and row['active'] and not mfa.check(store, uid, code, now=now):
        return False
    if action == 'disable':
        store.execute('mfa_recovery_clear', uid)
        store.execute('mfa_delete', uid)
    sessions.revoke_user(store, uid)
    store.execute('privacy_connector', uid)
    store.execute('audit', uid, 'security_'+action, str(uid))
    return True
