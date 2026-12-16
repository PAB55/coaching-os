"""Shared simulated membership mutations; caller owns the writer transaction."""
from datetime import datetime, timezone
from fastapi import HTTPException

PRICE = 2900
PERIOD = 30 * 86400


def start(store, uid, now, profile_version, consent_version, expected_cycle=None):
    """Activate explicitly or renew exactly one expired, renewal-enabled cycle."""
    if store.one('membership_owned', uid):
        raise HTTPException(409, 'Use Stripe test billing.')
    user = store.one('demo_client', uid)
    profile = store.one('profile_full', uid)
    if (not user or not profile or profile['appointment_status'] != 'completed'
            or profile['version'] != profile_version or not profile['approved']
            or not profile['confirmed'] or profile['ends'] > datetime.fromtimestamp(now, timezone.utc).isoformat()
            or not store.one('membership_consent', uid, consent_version)):
        raise HTTPException(403, 'Confirmed onboarding and billing consent required.')
    current = store.one('demo_membership', uid)
    if expected_cycle is not None and (not current or not current['renew']
            or current['cycle'] != expected_cycle or current['period_end'] > now):
        raise HTTPException(409, 'Renewal unavailable or already processed.')
    if current and current['period_end'] > now:
        return False
    cycle = current['cycle'] + 1 if current else 1
    if current:
        result = store.execute('demo_advance', PRICE, now+PERIOD, cycle, uid, current['cycle'], now)
    else:
        result = store.execute('demo_insert', uid, PRICE, now+PERIOD, cycle)
    if result.rowcount != 1:
        raise HTTPException(409, 'Membership changed; retry.')
    store.execute('demo_charge', uid, cycle, PRICE, now)
    return True


def cancel(store, uid):
    if store.one('membership_owned', uid):
        raise HTTPException(409, 'Use Stripe test billing.')
    store.execute('privacy_demo_renew', uid)
