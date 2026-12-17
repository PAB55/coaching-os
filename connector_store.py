"""Synthetic MCP identity and token binding. Caller owns auth and transaction."""
import hashlib
import re
import secrets
from datetime import datetime, timezone
from fastapi import HTTPException

PLATFORMS = ('claude', 'chatgpt')
TTL = 3600
SQL = {
    'connector_user': 'SELECT id,role,region,email FROM users WHERE id=?',
    'connector_profile': 'SELECT p.appointment_id,p.revision,p.version,p.approved,p.confirmed,a.status AS appointment_status,s.ends FROM companion_intakes p JOIN appointments a ON a.id=p.appointment_id AND a.user_id=p.user_id JOIN slots s ON s.id=a.slot_id WHERE p.user_id=? AND (p.goal_id IS NULL OR EXISTS (SELECT 1 FROM companion_goals g WHERE g.id=p.goal_id AND g.user_id=p.user_id))',
    'connector_setting': 'SELECT value FROM settings WHERE key=?',
    'connector_restored': "SELECT 1 FROM settings WHERE key='restored_offline' AND value='1'",
    'connector_issue': 'INSERT INTO companion_connector_tokens(user_id,platform,digest,expires,appointment_id,revision,service_revision) VALUES(?,?,?,?,?,?,?) ON CONFLICT(user_id,platform) DO UPDATE SET digest=excluded.digest,expires=excluded.expires,appointment_id=excluded.appointment_id,revision=excluded.revision,service_revision=excluded.service_revision',
    'connector_token': 'SELECT user_id,appointment_id,revision,service_revision FROM companion_connector_tokens WHERE digest=? AND expires>?',
    'connector_links': 'SELECT platform,expires FROM companion_connector_tokens WHERE user_id=? AND expires>? ORDER BY platform',
    'connector_revoke_platform': 'DELETE FROM companion_connector_tokens WHERE user_id=? AND platform=?',
}


from companion_access import billing_configuration, eligible_profile


def binding(store, uid, now, stripe_mode=False, stripe_key_valid=False):
    """Return the exact current authorization binding, or fail closed."""
    import service_control
    user = store.one('connector_user', uid)
    if not user or user['role']!='client' or user['region']!='NY' or not user['email'].endswith('@example.test'):
        return None
    if store.one('connector_restored'):
        return None
    service_state = service_control.state_shared(store)
    if service_state[0]!='running':
        return None
    profile=eligible_profile(store,uid,now,stripe_mode,stripe_key_valid)
    if profile is None:
        return None
    return (profile['appointment_id'],profile['revision'],service_state[1])


def issue_shared(store, uid, platform, now, stripe_mode=False, stripe_key_valid=False):
    if platform not in PLATFORMS:
        raise HTTPException(400,'Invalid platform.')
    current=binding(store,uid,now,stripe_mode,stripe_key_valid)
    if current is None:
        raise HTTPException(403,'Approved onboarding, consent and active membership required.')
    raw='cos_demo_'+secrets.token_urlsafe(32)
    store.execute('connector_issue',uid,platform,hashlib.sha256(raw.encode()).hexdigest(),now+TTL,*current)
    return raw


def principal_shared(store, raw, now, stripe_mode=False, stripe_key_valid=False):
    unauthorized={'WWW-Authenticate':'Bearer'}
    if type(raw) is not str or not re.fullmatch(r'cos_demo_[A-Za-z0-9_-]{43}',raw):
        raise HTTPException(401,'Connector access required.',headers=unauthorized)
    token=store.one('connector_token',hashlib.sha256(raw.encode()).hexdigest(),now)
    if not token:
        raise HTTPException(401,'Connector access expired or revoked.',headers=unauthorized)
    uid=token['user_id']
    current=binding(store,uid,now,stripe_mode,stripe_key_valid)
    if current is None:
        raise HTTPException(403,'Connector access unavailable.')
    if current!=(token['appointment_id'],token['revision'],token['service_revision']):
        raise HTTPException(403,'Connector authorization changed. Reconnect.')
    return uid


def links(store, uid, now):
    return store.rows('connector_links',uid,now)


def revoke_platform(store, uid, platform):
    if platform not in PLATFORMS:
        raise HTTPException(400,'Invalid platform.')
    store.execute('connector_revoke_platform',uid,platform)
