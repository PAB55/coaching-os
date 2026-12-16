"""Database-neutral, one-time MFA consumption; caller owns the transaction."""
import base64
import hashlib
import hmac
import struct
import time


def otp(secret, step):
    digest = hmac.new(base64.b32decode(secret), struct.pack('>Q', step), hashlib.sha1).digest()
    i = digest[-1] & 15
    return f'{(int.from_bytes(digest[i:i+4], "big") & 0x7fffffff) % 1000000:06d}'


def check(store, uid, code, recovery=True, now=None):
    if not isinstance(code, str) or not code or len(code) > 64:
        return False
    row = store.one('mfa_read', uid)
    if not row:
        return False
    step = int(time.time() if now is None else now) // 30
    if len(code) == 6 and code.isascii() and code.isdigit():
        for candidate in (step-1, step, step+1):
            if candidate >= 0 and candidate > row['last_step'] and hmac.compare_digest(otp(row['secret'], candidate), code):
                # Compare and swap: a concurrent use or enrollment change fails closed.
                return store.execute('mfa_advance', candidate, uid, row['last_step'], row['secret'], row['active'], row['created']).rowcount == 1
    if recovery and row['active']:
        digest = hashlib.sha256(code.strip().upper().encode()).hexdigest()
        return store.execute('mfa_recovery_consume', uid, digest, uid, row['secret'], row['created']).rowcount == 1
    return False
