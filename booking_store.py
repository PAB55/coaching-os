"""Shared appointment booking logic; SQLite runtime, PostgreSQL rehearsal only."""
from contextlib import contextmanager
from database_runtime import postgres_rehearsal_scope
from datetime import datetime, timezone
import time
from fastapi import HTTPException

# Placeholder conversion is limited to fixed, reviewed literals.
from memory_store import SQL as MEMORY_SQL
from coaching_feedback import SQL as FEEDBACK_SQL
from privacy_export import SQL as EXPORT_SQL
from connector_store import SQL as CONNECTOR_SQL
from companion_access import SQL as ACCESS_SQL
from development_reads import SQL as DEVELOPMENT_SQL

SQLITE = {
    **MEMORY_SQL,
    **FEEDBACK_SQL,
    **EXPORT_SQL,
    **CONNECTOR_SQL,
    **ACCESS_SQL,
    **DEVELOPMENT_SQL,
    'engagement_checkin': 'INSERT INTO companion_checkins(user_id,day,available,worked,status,blocker) VALUES(?,?,?,?,?,?) ON CONFLICT(user_id,day) DO UPDATE SET available=excluded.available,worked=excluded.worked,status=excluded.status,blocker=excluded.blocker',
    'engagement_reminder': 'INSERT INTO companion_reminder_prefs(user_id,cadence,hour,weekday) VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET cadence=excluded.cadence,hour=excluded.hour,weekday=excluded.weekday',
    'engagement_course_enabled': 'SELECT 1 FROM companion_course_catalog WHERE course=? AND enabled=1',
    'engagement_enrolled': 'SELECT 1 FROM companion_enrollments WHERE user_id=? AND course=?',
    'engagement_enroll': 'INSERT INTO companion_enrollments(user_id,course) VALUES(?,?) ON CONFLICT(user_id,course) DO NOTHING',
    'engagement_lesson_add': 'INSERT INTO companion_course_progress(user_id,course,lesson) VALUES(?,?,?) ON CONFLICT(user_id,course,lesson) DO NOTHING',
    'engagement_lesson_remove': 'DELETE FROM companion_course_progress WHERE user_id=? AND course=? AND lesson=?',
    'progress_owned_goal': 'SELECT id FROM companion_goals WHERE user_id=? AND id=?',
    'progress_owned_step': 'SELECT s.done FROM companion_steps s JOIN companion_goals g ON g.id=s.goal_id WHERE g.user_id=? AND g.id=? AND s.ordinal=?',
    'progress_update': 'UPDATE companion_steps SET done=? WHERE goal_id=? AND ordinal=? AND done=? AND EXISTS (SELECT 1 FROM companion_goals WHERE id=companion_steps.goal_id AND user_id=?)',
    'progress_event': 'INSERT INTO companion_step_events(user_id,goal_id,ordinal,done,day) VALUES(?,?,?,?,?)',
    'demo_client': "SELECT id FROM users WHERE id=? AND role='client' AND region='NY'",
    'demo_membership': 'SELECT * FROM companion_memberships WHERE user_id=?',
    'demo_insert': 'INSERT INTO companion_memberships(user_id,price,period_end,renew,cycle) VALUES(?,?,?,1,?) ON CONFLICT(user_id) DO NOTHING',
    'demo_advance': 'UPDATE companion_memberships SET price=?,period_end=?,renew=1,cycle=? WHERE user_id=? AND cycle=? AND period_end<=?',
    'demo_charge': 'INSERT INTO companion_charges(user_id,cycle,amount,created) VALUES(?,?,?,?)',
    'access_client': "SELECT id FROM users WHERE id=? AND role='client'",
    'access_invalidate': 'UPDATE access_tokens SET used=1 WHERE user_id=? AND used=0',
    'access_insert': 'INSERT INTO access_tokens(digest,user_id,expires) VALUES(?,?,?)',
    'access_valid': "SELECT t.user_id FROM access_tokens t JOIN users u ON u.id=t.user_id WHERE t.digest=? AND t.used=0 AND t.expires>? AND u.role='client'",
    'access_claim': 'UPDATE access_tokens SET used=1 WHERE digest=? AND used=0 AND expires>?',
    'access_password': "UPDATE users SET password=? WHERE id=? AND role='client'",
    'access_rate': 'INSERT INTO rate_limits(key,count,bucket) VALUES(?,1,?) ON CONFLICT(key) DO UPDATE SET count=CASE WHEN rate_limits.bucket=excluded.bucket THEN rate_limits.count+1 ELSE 1 END,bucket=excluded.bucket',
    'access_rate_read': 'SELECT count FROM rate_limits WHERE key=?',
    'mfa_start': 'INSERT INTO mfa(user_id,secret,created) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET secret=excluded.secret,created=excluded.created,last_step=-1 WHERE mfa.active=0',
    'mfa_enable': 'UPDATE mfa SET active=1 WHERE user_id=? AND active=0 AND secret=? AND created=?',
    'mfa_delete': 'DELETE FROM mfa WHERE user_id=?',
    'mfa_recovery_clear': 'DELETE FROM mfa_recovery WHERE user_id=?',
    'mfa_recovery_add': 'INSERT INTO mfa_recovery(user_id,digest) VALUES(?,?)',
    'session_delete_others': 'DELETE FROM sessions WHERE user_id=? AND token<>?',
    'mfa_read': 'SELECT * FROM mfa WHERE user_id=?',
    'mfa_advance': 'UPDATE mfa SET last_step=? WHERE user_id=? AND last_step=? AND secret=? AND active=? AND created=?',
    'mfa_recovery_consume': 'DELETE FROM mfa_recovery WHERE user_id=? AND digest=? AND EXISTS (SELECT 1 FROM mfa WHERE user_id=? AND active=1 AND secret=? AND created=?)',
    'session_identity': 'SELECT u.*,s.csrf FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>?',
    'session_insert': 'INSERT INTO sessions(token,user_id,csrf,expires) VALUES(?,?,?,?)',
    'session_delete': 'DELETE FROM sessions WHERE token=?',
    'session_delete_user': 'DELETE FROM sessions WHERE user_id=?',
    'profile_full': 'SELECT p.*,a.status AS appointment_status,s.starts,s.ends FROM companion_intakes p JOIN appointments a ON a.id=p.appointment_id JOIN slots s ON s.id=a.slot_id WHERE p.user_id=?',
    'save_profile': 'UPDATE companion_intakes SET version=?,domain=?,days=?,minutes=?,blocker=?,style=?,cadence=?,approved=?,confirmed=NULL,revision=revision+1,tone=?,detail=?,format=?,accountability=? WHERE user_id=? AND appointment_id=? AND revision=? AND confirmed IS NULL',
    'confirm_profile': 'UPDATE companion_intakes SET confirmed=?,goal_id=? WHERE user_id=? AND appointment_id=? AND revision=? AND confirmed IS NULL',
    'roadmap_record': 'SELECT r.* FROM companion_goal_reviews r JOIN companion_goals g ON g.id=r.goal_id AND g.user_id=r.user_id WHERE r.user_id=? AND r.goal_id=?',
    'roadmap_step': 'UPDATE companion_steps SET due=? WHERE goal_id=? AND ordinal=? AND done=0 AND EXISTS (SELECT 1 FROM companion_goals g WHERE g.id=companion_steps.goal_id AND g.user_id=?)',
    'roadmap_goal': 'UPDATE companion_goals SET days=?,minutes=?,due=?,blocker=? WHERE id=? AND user_id=?',
    'roadmap_save': 'INSERT INTO companion_goal_reviews(goal_id,user_id,reviewed,revision,decision,completed,remaining_minutes) VALUES(?,?,?,?,?,?,?) ON CONFLICT(goal_id) DO UPDATE SET reviewed=excluded.reviewed,revision=excluded.revision,decision=excluded.decision,completed=excluded.completed,remaining_minutes=excluded.remaining_minutes WHERE companion_goal_reviews.user_id=excluded.user_id AND companion_goal_reviews.revision=?',
    'goal_count': 'SELECT COUNT(*) AS n FROM companion_goals WHERE user_id=?',
    'goal_list': 'SELECT g.*,s.ordinal AS step_ordinal,s.due AS step_due,s.done AS step_done FROM companion_goals g LEFT JOIN companion_steps s ON s.goal_id=g.id WHERE g.user_id=? ORDER BY g.id DESC,s.ordinal',
    'goal_detail': 'SELECT g.*,s.ordinal AS step_ordinal,s.due AS step_due,s.done AS step_done FROM companion_goals g LEFT JOIN companion_steps s ON s.goal_id=g.id WHERE g.user_id=? AND g.id=? ORDER BY s.ordinal',
    'checkin_insights': 'SELECT day,worked,blocker FROM companion_checkins WHERE user_id=? AND day BETWEEN ? AND ? ORDER BY day',
    'checkin_outcomes': 'SELECT day,blocker,status,worked FROM companion_checkins WHERE user_id=? AND day BETWEEN ? AND ? ORDER BY day',
    'goal_insert': 'INSERT INTO companion_goals(user_id,domain,days,minutes,created,due,blocker) VALUES(?,?,?,?,?,?,?)',
    'goal_step': 'INSERT INTO companion_steps(goal_id,ordinal,due,done) VALUES(?,?,?,0)',
    'goal_blocker': 'UPDATE companion_goals SET blocker=? WHERE id=? AND user_id=?',
    'intake_profile': 'SELECT p.*,a.status AS appointment_status FROM companion_intakes p JOIN appointments a ON a.id=p.appointment_id WHERE p.user_id=?',
    'unresolved_intake': "SELECT 1 FROM stripe_intake_orders WHERE user_id=? AND status IN ('pending','refund_due')",
    'intake_order': 'SELECT * FROM stripe_intake_orders WHERE id=?',
    'reserve_intake': "INSERT INTO stripe_intake_orders(id,user_id,slot_id,amount,created,expires,status) VALUES(?,?,?,?,?,?,'pending')",
    'intake_appointment': "INSERT INTO appointments(user_id,slot_id,status) VALUES(?,?,'booked')",
    'delete_intake_profile': 'DELETE FROM companion_intakes WHERE user_id=?',
    'membership_order': 'SELECT * FROM stripe_membership_orders WHERE id=?',
    'membership_owned': "SELECT * FROM stripe_membership_orders WHERE user_id=? ORDER BY CASE WHEN status IN ('expired','canceled','incomplete_expired') THEN 1 ELSE 0 END,created DESC,id DESC LIMIT 1",
    'membership_paid_evidence': 'SELECT 1 FROM stripe_membership_invoices WHERE order_id=? AND amount=? AND period_end=? AND verified=? AND valid=1 AND period_start<=? AND period_end>?',
    'membership_open': "SELECT id FROM stripe_membership_orders WHERE user_id=? AND status NOT IN ('expired','canceled','incomplete_expired')",
    'membership_consent': 'SELECT 1 FROM companion_consents WHERE user_id=? AND version=?',
    'membership_reserve': 'INSERT INTO stripe_membership_orders(id,user_id,amount,created,expires,appointment_id,revision) VALUES(?,?,?,?,?,?,?)',
    'membership_bind': 'UPDATE stripe_membership_orders SET session_id=? WHERE id=? AND (session_id IS NULL OR session_id=?)',
    'membership_cancel': "UPDATE stripe_membership_orders SET cancel_requested=1,renew=0,generation=generation+1 WHERE id=? AND cancel_requested=0 AND status NOT IN ('expired','canceled','incomplete_expired')",
    'membership_claim': 'UPDATE stripe_membership_orders SET generation=?,verified=0 WHERE id=? AND generation=?',
    'membership_invoice': 'SELECT * FROM stripe_membership_invoices WHERE id=?',
    'membership_invoice_upsert': 'INSERT INTO stripe_membership_invoices(id,order_id,amount,period_start,period_end,verified,valid) VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET verified=excluded.verified,valid=excluded.valid',
    'membership_apply': 'UPDATE stripe_membership_orders SET status=?,subscription_id=COALESCE(?,subscription_id),customer_id=COALESCE(?,customer_id),period_end=?,renew=?,verified=? WHERE id=? AND generation=?',
    'privacy_user': "SELECT id FROM users WHERE id=? AND role='client'",
    'privacy_connector': 'DELETE FROM companion_connector_tokens WHERE user_id=?',
    'privacy_stripe_revoke': "UPDATE stripe_membership_orders SET revoked=1,cancel_requested=1,period_end=0,renew=0,generation=generation+1 WHERE user_id=? AND status NOT IN ('expired','canceled','incomplete_expired') AND (revoked=0 OR cancel_requested=0 OR period_end<>0 OR renew<>0)",
    'privacy_pending_intake': "UPDATE stripe_intake_orders SET cancel_requested=1 WHERE user_id=? AND status='pending'",
    'privacy_bookmarks': 'DELETE FROM companion_bookmarks WHERE user_id=?',
    'privacy_memory': 'DELETE FROM companion_memory WHERE user_id=?',
    'privacy_preferences': 'DELETE FROM companion_preferences WHERE user_id=?',
    'privacy_turns': 'DELETE FROM companion_turns WHERE user_id=?',
    'privacy_reviews': 'DELETE FROM companion_goal_reviews WHERE user_id=?',
    'privacy_checkins': 'DELETE FROM companion_checkins WHERE user_id=?',
    'privacy_events': 'DELETE FROM companion_step_events WHERE user_id=?',
    'privacy_progress': 'DELETE FROM companion_course_progress WHERE user_id=?',
    'privacy_enrollments': 'DELETE FROM companion_enrollments WHERE user_id=?',
    'privacy_reminders': 'DELETE FROM companion_reminder_prefs WHERE user_id=?',
    'privacy_outbox': "UPDATE outbox SET status='suppressed' WHERE kind='companion_reminder' AND status='queued' AND recipient=(SELECT email FROM users WHERE id=?)",
    'privacy_intake_goal': 'DELETE FROM companion_goals WHERE id=? AND user_id=?',
    'privacy_goals': 'DELETE FROM companion_goals WHERE user_id=?',
    'privacy_consents': 'DELETE FROM companion_consents WHERE user_id=?',
    'privacy_demo_renew': 'UPDATE companion_memberships SET renew=0 WHERE user_id=?',
    'insert_intake_profile': 'INSERT INTO companion_intakes(user_id,appointment_id,version) VALUES(?,?,?)',
    'insert_demo_intake_payment': 'INSERT INTO companion_intake_payments(appointment_id,user_id,amount,created) VALUES(?,?,?,?)',
    'paid_intake_booked': "UPDATE stripe_intake_orders SET status='booked',payment_intent=?,appointment_id=? WHERE id=? AND status='pending'",
    'paid_intake_refund_due': "UPDATE stripe_intake_orders SET status='refund_due',payment_intent=? WHERE id=? AND status='pending'",
    'intake_user_email': 'SELECT email FROM users WHERE id=?',
    'audit': 'INSERT INTO audit(actor,action,entity) VALUES(?,?,?)',
    'slot': 'SELECT * FROM slots WHERE id=?',
    'availability_overlap': 'SELECT 1 FROM slots WHERE closed=0 AND starts<? AND ends>?',
    'availability_start': 'SELECT id,ends,kind,closed FROM slots WHERE starts=?',
    'availability_reopen': 'UPDATE slots SET closed=0 WHERE id=? AND closed=1',
    'availability_insert': 'INSERT INTO slots(starts,ends,kind) VALUES(?,?,?)',
    'availability_close': 'UPDATE slots SET closed=1 WHERE id=?',
    'unsettled_slot': "SELECT 1 FROM stripe_intake_orders WHERE slot_id=? AND status IN ('pending','booked','refund_due')",
    'intake_attendance': 'SELECT p.appointment_id,a.status AS appointment_status,s.ends FROM companion_intakes p JOIN appointments a ON a.id=p.appointment_id JOIN slots s ON s.id=a.slot_id WHERE p.user_id=?',
    'occupied': "SELECT 1 FROM appointments WHERE slot_id=? AND status!='cancelled'",
    'held': "SELECT 1 FROM stripe_intake_orders o JOIN slots s ON s.id=o.slot_id WHERE o.status='pending' AND s.starts<? AND s.ends>?",
    'overlap': "SELECT 1 FROM appointments a JOIN slots s ON s.id=a.slot_id WHERE a.status!='cancelled' AND s.starts<? AND s.ends>?",
    'agreement': 'SELECT 1 FROM acceptances WHERE user_id=? AND version=(SELECT MAX(version) FROM agreements)',
    'purchase': 'SELECT * FROM purchases WHERE id=?',
    'used': "SELECT COUNT(*) AS used FROM appointments WHERE purchase_id=? AND status!='cancelled'",
    'lead_booking': "SELECT 1 FROM appointments WHERE lead_id=? AND status='booked'",
    'insert': "INSERT INTO appointments(user_id,lead_id,slot_id,purchase_id,status) VALUES(?,?,?,?,'booked')",
    'outbox': "INSERT INTO outbox(recipient,kind,body,event_key,marketing) VALUES(?,?,?,?,?) ON CONFLICT(event_key) DO NOTHING",
    'appointment': 'SELECT * FROM appointments WHERE id=?',
    'intake': 'SELECT 1 FROM companion_intakes WHERE appointment_id=?',
    'set_status': "UPDATE appointments SET status=? WHERE id=? AND status='booked'",
    'stripe_refund_due': "UPDATE stripe_intake_orders SET status='refund_due' WHERE appointment_id=? AND status='booked' AND EXISTS(SELECT 1 FROM appointments WHERE id=? AND status='cancelled')",
    'demo_refund': "UPDATE companion_intake_payments SET refunded=? WHERE appointment_id=? AND refunded IS NULL AND EXISTS(SELECT 1 FROM appointments WHERE id=? AND status='cancelled')",
    'lead_completed': "UPDATE leads SET stage='discovery_completed' WHERE id=?",
    'lead_followup': 'INSERT INTO tasks(lead_id,title) VALUES(?,?)',
    'lead_stage': "UPDATE leads SET stage='discovery_booked' WHERE id=?",
}
POSTGRES = {name: sql.replace('?', '%s') for name, sql in SQLITE.items()}
POSTGRES['insert'] += ' RETURNING id'
POSTGRES['intake_appointment'] += ' RETURNING id'
POSTGRES['goal_insert'] += ' RETURNING id'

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

    def rows(self, name, *params):
        """Normalize reviewed SELECT results across SQLite tuples/Rows and PG dict rows."""
        cursor = self.execute(name, *params)
        columns = [column[0] for column in cursor.description]
        return [dict(row) if hasattr(row, 'keys') else dict(zip(columns, row))
                for row in cursor.fetchall()]

    def insert(self, *params):
        return self.insert_id('insert', *params)

    def insert_id(self, name, *params):
        cursor = self.execute(name, *params)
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


def mark_cancelled_refunds(store, appointment_id, now=None):
    """Record refund obligations only; no Stripe provider request is made."""
    store.execute('stripe_refund_due', appointment_id, appointment_id)
    store.execute('demo_refund', int(time.time()) if now is None else now, appointment_id, appointment_id)


def transition(store, appointment_id, actor, action, now=None):
    """Caller must authenticate actor and serialize all schedule writers."""
    if action not in ('cancel','complete') or actor['role'] not in ('owner','client'):
        fail(400, 'Invalid appointment transition.')
    if action == 'complete' and actor['role'] != 'owner':
        fail(403, 'Owner required.')
    appointment = store.one('appointment', appointment_id)
    if not appointment or (actor['role']=='client' and appointment['user_id'] != actor['id']):
        fail(404, 'Appointment not found.')
    if appointment['status'] != 'booked':
        fail(409, 'Appointment is not booked.')
    if action == 'complete' and store.one('intake', appointment_id):
        fail(409, 'Complete companion intake through its attendance workflow.')
    result = store.execute('set_status', 'completed' if action=='complete' else 'cancelled', appointment_id)
    if result.rowcount != 1:
        fail(409, 'Appointment changed.')
    if action == 'cancel':
        mark_cancelled_refunds(store, appointment_id, now)
    elif appointment['lead_id']:
        store.execute('lead_completed', appointment['lead_id'])
        store.execute('lead_followup', appointment['lead_id'], 'Follow up on discovery session')


@contextmanager
def postgres_transaction(connection):
    """Disposable rehearsal only; all participating writers use the same lock.

    READ COMMITTED lets a waiting writer observe the previous writer's commit.
    The coarse lock is a migration bridge, not a production concurrency design.
    """
    with postgres_rehearsal_scope(connection) as active:
        yield BookingStore(active, 'postgres-rehearsal')


def intake_slot(store, uid, slot_id, now):
    """Shared synthetic intake slot validation; caller owns transaction."""
    profile = store.one('intake_profile', uid)
    if (profile and profile['appointment_status'] != 'cancelled') or store.one('unresolved_intake', uid):
        fail(409, 'Resolve existing intake order or appointment first.')
    slot = store.one('slot', slot_id)
    if not slot or slot['closed'] or slot['kind'] != 'discovery' or slot['starts'] <= now.isoformat():
        fail(409, 'Slot unavailable.')
    if store.one('overlap', slot['ends'], slot['starts']) or store.one('held', slot['ends'], slot['starts']):
        fail(409, 'Slot unavailable.')
    return slot


def reserve_intake(store, uid, slot_id, fee, order_id, now=None):
    """Create a durable test checkout hold before leaving the transaction."""
    now = datetime.now(timezone.utc) if now is None else now
    if type(fee) is not int or not 50 <= fee <= 100000:
        fail(409, 'Invalid test intake fee.')
    slot = intake_slot(store, uid, slot_id, now)
    created = int(now.timestamp())
    expires = created + 3600
    if datetime.fromisoformat(slot['starts']).timestamp() <= expires:
        fail(409, 'Select a slot more than one hour away.')
    store.execute('reserve_intake', order_id, uid, slot_id, fee, created, expires)
    return order_id


def create_intake(store, uid, slot_id, version, message):
    aid = store.insert_id('intake_appointment', uid, slot_id)
    store.execute('delete_intake_profile', uid)
    store.execute('insert_intake_profile', uid, aid, version)
    user = store.one('intake_user_email', uid)
    store.execute('outbox', user['email'], 'appointment', message, f'appointment:{aid}', 0)
    return aid


def book_demo_intake(store, uid, slot_id, fee, version, now=None):
    now = datetime.now(timezone.utc) if now is None else now
    intake_slot(store, uid, slot_id, now)
    aid = create_intake(store, uid, slot_id, version, 'A synthetic companion intake appointment was scheduled.')
    if fee:
        store.execute('insert_demo_intake_payment', aid, uid, fee, int(now.timestamp()))
    return aid


def finalize_paid_intake(store, order_id, payment_intent, version, now=None):
    """Apply an already verified Stripe test payment; never calls a provider."""
    now = datetime.now(timezone.utc) if now is None else now
    order = store.one('intake_order', order_id)
    if not order:
        fail(404, 'Order not found.')
    if order['status'] != 'pending':
        return order['status']
    slot = store.one('slot', order['slot_id'])
    profile = store.one('intake_profile', order['user_id'])
    conflict = not slot or store.one('overlap', slot['ends'], slot['starts'])
    if (order['cancel_requested'] or conflict or slot['closed'] or slot['kind'] != 'discovery'
            or (profile and profile['appointment_status'] != 'cancelled') or slot['starts'] <= now.isoformat()):
        store.execute('paid_intake_refund_due', payment_intent, order_id)
        return 'refund_due'
    aid = create_intake(store, order['user_id'], order['slot_id'], version, 'Test-mode paid intake booked.')
    result = store.execute('paid_intake_booked', payment_intent, aid, order_id)
    if result.rowcount != 1:
        fail(409, 'Order changed.')
    store.execute('audit', None, 'stripe_test_intake_booked', order_id)
    return 'booked'


def complete_intake(store, uid, actor, attended, now=None):
    """Confirm attendance under the shared schedule writer transaction."""
    if actor['role'] != 'owner':
        fail(403, 'Owner required.')
    now = datetime.now(timezone.utc) if now is None else now
    profile = store.one('profile_owned', uid)
    if not profile:
        fail(404, 'Intake not found.')
    if profile['appointment_status'] != 'booked' or profile['ends'] > now.isoformat() or attended is not True:
        fail(409, 'The booked session must have ended and attendance must be confirmed.')
    if store.execute('set_status', 'completed', profile['appointment_id']).rowcount != 1:
        fail(409, 'Appointment changed.')



def revoke_companion(store, uid, actor, mode):
    """Revoke locally under the shared writer lock; never call a billing provider.

    A profile reset removes its generated goal, not unrelated goals or consent.
    Full withdrawal additionally removes all companion goals and consent. Billing
    evidence and rate-limit counters are retained, not treated as personal plans.
    """
    if mode not in ('reset', 'revoke', 'withdraw'):
        fail(400, 'Invalid privacy action.')
    if mode == 'revoke':
        if actor['role'] != 'owner':
            fail(403, 'Owner required.')
    elif actor['role'] != 'client' or actor['id'] != uid:
        fail(403, 'Client required.')
    if not store.one('privacy_user', uid):
        fail(404, 'Client not found.')
    p = store.one('profile_full', uid)
    if mode != 'withdraw' and not p:
        fail(404, 'Intake not found.')
    if p and p['appointment_status'] == 'booked':
        appointment = store.one('appointment', p['appointment_id'])
        if not appointment or appointment['user_id'] != uid:
            fail(409, 'Intake appointment ownership mismatch.')
        transition(store, p['appointment_id'], actor, 'cancel')
    for key in ('privacy_connector', 'privacy_stripe_revoke', 'privacy_pending_intake',
                'privacy_bookmarks', 'privacy_memory', 'privacy_preferences',
                'privacy_turns', 'privacy_reviews', 'privacy_checkins', 'privacy_events',
                'privacy_progress', 'privacy_enrollments', 'privacy_reminders', 'privacy_outbox'):
        store.execute(key, uid)
    store.execute('delete_intake_profile', uid)
    if mode == 'withdraw':
        store.execute('privacy_goals', uid)
        store.execute('privacy_consents', uid)
    elif p['goal_id']:
        store.execute('privacy_intake_goal', p['goal_id'], uid)
    store.execute('privacy_demo_renew', uid)
