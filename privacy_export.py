"""Reviewed personal-data export; caller authenticates client and owns a read snapshot."""
from fastapi import HTTPException

# Explicit columns only. Never export password hashes, session/MFA/connector
# credentials, provider identifiers not already in the contract, or internal audit.
SQL = {
    'export_profile': "SELECT id,email,name,role,region,marketing,created FROM users WHERE id=? AND role='client'",
    'export_purchases': 'SELECT id,program_id,amount,credits,status,created FROM purchases WHERE user_id=?',
    'export_subscriptions': 'SELECT id,program_id,amount,credits,status,cycle,created FROM subscriptions WHERE user_id=?',
    'export_appointments': 'SELECT a.id,a.status,s.starts,s.ends FROM appointments a JOIN slots s ON s.id=a.slot_id WHERE a.user_id=?',
    'export_agreements': 'SELECT a.version,a.created,g.body,g.hash FROM acceptances a JOIN agreements g ON g.version=a.version WHERE a.user_id=?',
    'export_tasks': 'SELECT id,title,done,created FROM tasks WHERE user_id=?',
    'export_requests': 'SELECT id,kind,status,created FROM privacy WHERE user_id=?',
    'export_companion_membership': 'SELECT price,period_end,renew,cycle FROM companion_memberships WHERE user_id=?',
    'export_companion_charges': 'SELECT cycle,amount,created FROM companion_charges WHERE user_id=?',
    'export_companion_consents': 'SELECT version,accepted FROM companion_consents WHERE user_id=?',
    'export_companion_responses': 'SELECT topic,reply,created FROM companion_turns WHERE user_id=?',
    'export_companion_usage': 'SELECT day,count FROM companion_usage WHERE user_id=?',
    'export_companion_memory': 'SELECT m.enabled,CASE WHEN m.updated>=? AND g.id IS NOT NULL THEN m.goal_id END AS goal_id,CASE WHEN m.updated>=? AND g.id IS NOT NULL THEN m.intent END AS intent,CASE WHEN m.updated>=? AND g.id IS NOT NULL THEN m.updated END AS updated FROM companion_memory m LEFT JOIN companion_goals g ON g.id=m.goal_id AND g.user_id=m.user_id WHERE m.user_id=? AND m.enabled=1',
    'export_companion_bookmarks': 'SELECT b.goal_id,b.focus,b.updated FROM companion_bookmarks b JOIN companion_goals g ON g.id=b.goal_id AND g.user_id=b.user_id WHERE b.user_id=? AND b.updated>=?',
    'export_companion_provider_usage': 'SELECT day,count FROM companion_provider_usage WHERE user_id=?',
    'export_companion_goal_reviews': 'SELECT r.goal_id,r.reviewed,r.revision,r.decision,r.completed,r.remaining_minutes FROM companion_goal_reviews r JOIN companion_goals g ON g.id=r.goal_id AND g.user_id=r.user_id WHERE r.user_id=?',
    'export_companion_checkins': 'SELECT day,available,worked,status,blocker FROM companion_checkins WHERE user_id=?',
    'export_companion_step_events': 'SELECT e.goal_id,e.ordinal,e.done,e.day FROM companion_step_events e JOIN companion_goals g ON g.id=e.goal_id AND g.user_id=e.user_id WHERE e.user_id=?',
    'export_companion_reminders': 'SELECT cadence,hour,weekday FROM companion_reminder_prefs WHERE user_id=?',
    'export_companion_enrollments': 'SELECT course FROM companion_enrollments WHERE user_id=?',
    'export_companion_lessons': 'SELECT course,lesson FROM companion_course_progress WHERE user_id=?',
    'export_stripe_test_membership_orders': 'SELECT id,amount,created,status,period_end,verified,cancel_requested,revoked,renew FROM stripe_membership_orders WHERE user_id=?',
    'export_stripe_test_membership_invoices': 'SELECT i.id,i.amount,i.period_start,i.period_end,i.valid FROM stripe_membership_invoices i JOIN stripe_membership_orders o ON o.id=i.order_id WHERE o.user_id=?',
    'export_stripe_test_intake_orders': 'SELECT o.id,o.slot_id,o.amount,o.created,o.status,CASE WHEN a.id IS NOT NULL THEN o.appointment_id END AS appointment_id,o.cancel_requested FROM stripe_intake_orders o LEFT JOIN appointments a ON a.id=o.appointment_id AND a.user_id=o.user_id WHERE o.user_id=?',
    'export_companion_intake_payments': 'SELECT p.appointment_id,p.amount,p.created,p.refunded FROM companion_intake_payments p JOIN appointments a ON a.id=p.appointment_id AND a.user_id=p.user_id WHERE p.user_id=?',
    'export_companion_preferences': 'SELECT tone,detail,format,accountability FROM companion_preferences WHERE user_id=?',
    'export_companion_intake': 'SELECT p.appointment_id,p.version,p.domain,p.days,p.minutes,p.blocker,p.style,p.cadence,p.tone,p.detail,p.format,p.accountability,p.approved,p.confirmed,p.revision,p.goal_id FROM companion_intakes p JOIN appointments a ON a.id=p.appointment_id AND a.user_id=p.user_id WHERE p.user_id=? AND (p.goal_id IS NULL OR EXISTS (SELECT 1 FROM companion_goals g WHERE g.id=p.goal_id AND g.user_id=p.user_id))',
    'export_referral_active': 'SELECT 1 FROM referral_codes WHERE user_id=? AND active=1',
    'export_referral_attributed': 'SELECT 1 FROM referrals WHERE new_user_id=?',
    'export_mfa_enabled': 'SELECT 1 FROM mfa WHERE user_id=? AND active=1',
    'export_lead': 'SELECT name,email,region,interest,source,stage,marketing,created FROM leads WHERE email=?',
}

EXPORT_SECTIONS = ('purchases', 'subscriptions', 'appointments', 'agreements', 'tasks', 'requests', 'companion_membership', 'companion_charges', 'companion_consents', 'companion_responses', 'companion_usage', 'companion_memory', 'companion_bookmarks', 'companion_provider_usage', 'companion_goal_reviews', 'companion_checkins', 'companion_step_events', 'companion_reminders', 'companion_enrollments', 'companion_lessons', 'stripe_test_membership_orders', 'stripe_test_membership_invoices', 'stripe_test_intake_orders', 'companion_intake_payments', 'companion_preferences', 'companion_intake')

def personal_export_shared(store, uid, now):
    """Use one caller-owned snapshot and one retention-clock reading."""
    if type(uid) is not int or uid <= 0:
        raise HTTPException(404, 'Client not found.')
    profile = store.rows('export_profile', uid)
    if not profile:
        raise HTTPException(404, 'Client not found.')
    data = {'profile': profile[0]}
    for section in EXPORT_SECTIONS:
        params = (uid,)
        if section == 'companion_memory':
            params = (now-2592000,)*3 + (uid,)
        elif section == 'companion_bookmarks':
            params = (uid, now-7776000)
        data[section] = store.rows('export_'+section, *params)
    import coaching_feedback, planner
    data['companion_coaching_feedback'] = coaching_feedback.export_shared(store, uid)
    data['companion_goals'] = planner.goals_shared(store, uid)
    data['referral_preferences'] = {
        'link_active': bool(store.one('export_referral_active', uid)),
        'signup_attributed': bool(store.one('export_referral_attributed', uid)),
    }
    data['account_security'] = {'mfa_enabled': bool(store.one('export_mfa_enabled', uid))}
    data['lead'] = store.rows('export_lead', profile[0]['email'])
    return data
