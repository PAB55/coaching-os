"""Shared companion authorization and local billing reads; no provider requests."""
from datetime import datetime, timezone

SQL = {
    'profile_owned': 'SELECT p.*,a.status AS appointment_status,s.starts,s.ends FROM companion_intakes p JOIN appointments a ON a.id=p.appointment_id AND a.user_id=p.user_id JOIN slots s ON s.id=a.slot_id WHERE p.user_id=? AND (p.goal_id IS NULL OR EXISTS (SELECT 1 FROM companion_goals g WHERE g.id=p.goal_id AND g.user_id=p.user_id))',
    'intake_available': "SELECT s.* FROM slots s WHERE s.closed=0 AND s.kind='discovery' AND s.starts>? AND NOT EXISTS(SELECT 1 FROM appointments a JOIN slots b ON b.id=a.slot_id WHERE a.status!='cancelled' AND b.starts<s.ends AND b.ends>s.starts) AND NOT EXISTS(SELECT 1 FROM stripe_intake_orders o JOIN slots b ON b.id=o.slot_id WHERE o.status='pending' AND b.starts<s.ends AND b.ends>s.starts) ORDER BY s.starts,s.id",
    'intake_payment_owned': 'SELECT p.* FROM companion_intake_payments p JOIN companion_intakes i ON i.appointment_id=p.appointment_id AND i.user_id=p.user_id JOIN appointments a ON a.id=p.appointment_id AND a.user_id=p.user_id WHERE p.user_id=?',
}


def profile_ready(profile, version, now):
    """One shared readiness predicate. now is an aware UTC datetime."""
    return bool(profile and profile['appointment_status']=='completed'
                and profile['version']==version and profile['approved']
                and profile['confirmed'] and profile['ends']<=now.isoformat())


def ready_profile(store, uid, now):
    import onboarding
    p=store.one('profile_owned',uid)
    return p if profile_ready(p,onboarding.VERSION,now) else None


def billing_configuration():
    """Local configuration validation only; never contact Stripe."""
    import stripe_membership as sm
    if not sm.enabled():
        return False, False
    try:
        sm.key()
    except ValueError:
        return True, False
    return True, True


def membership(store, uid, now, stripe_mode, stripe_key_valid):
    """Keep billing evidence readable; never fall back to demo on a Stripe order."""
    import stripe_membership as sm
    if stripe_mode or store.one('membership_owned',uid):
        return sm.entitlement_shared(store,uid,now) if stripe_mode and stripe_key_valid else None
    return store.one('demo_membership',uid)


def eligible_profile(store, uid, now, stripe_mode, stripe_key_valid):
    """Core client development eligibility, distinct from connector-only gates."""
    import companion
    if not store.one('demo_client',uid):
        return None
    p=ready_profile(store,uid,datetime.fromtimestamp(now,timezone.utc))
    if not p or not store.one('membership_consent',uid,companion.VERSION):
        return None
    m=membership(store,uid,now,stripe_mode,stripe_key_valid)
    return p if companion.active(m,now) else None
