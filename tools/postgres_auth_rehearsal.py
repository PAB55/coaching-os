"""Disposable PostgreSQL authentication scenarios; never a production entry point."""
import base64
import hashlib
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from booking_store import postgres_transaction
import mfa_store as mfa
import session_store as sessions


def rehearse_auth(control, connect, schema):
    # Invoked only after the parent rehearsal has created its empty fixture schema.
    if schema != 'coaching_booking_rehearsal':
        raise ValueError('Unexpected rehearsal schema.')
    uid = control.execute(
        "INSERT INTO users(email,name,password,role) VALUES('auth-rehearsal@example.test','Auth fixture','not-a-login','client') RETURNING id"
    ).fetchone()['id']
    secret = base64.b32encode(b'12345678901234567890').decode()
    recovery = hashlib.sha256(b'AUTH-RECOVERY-FIXTURE').hexdigest()
    control.execute('INSERT INTO mfa(user_id,secret,active,created) VALUES(%s,%s,1,1)', (uid, secret))
    control.execute('INSERT INTO mfa_recovery(user_id,digest) VALUES(%s,%s)', (uid, recovery))

    def race(worker):
        barrier = Barrier(2)

        def attempt(_):
            with connect() as c:
                c.execute('SET search_path TO coaching_booking_rehearsal, pg_catalog')
                barrier.wait(timeout=5)
                with postgres_transaction(c) as store:
                    return worker(store)

        with ThreadPoolExecutor(2) as pool:
            return list(pool.map(attempt, range(2)))

    now = 3000
    with postgres_transaction(control) as store:
        first = sessions.issue(store, uid, now=now)
        independent = sessions.issue(store, uid, now=now)
        rotated = sessions.issue(store, uid, previous=first, now=now+1)
        assert sessions.identity(store, first, now=now+2) is None
        assert sessions.identity(store, independent, now=now+2)['id'] == uid
        assert sessions.identity(store, rotated, now=now+2)['id'] == uid
        assert sessions.identity(store, rotated, now=now+1+sessions.TTL) is None
        assert sessions.identity(store, 'invalid-token', now=now+2) is None
    persisted = control.execute('SELECT token FROM sessions WHERE user_id=%s', (uid,)).fetchall()
    assert {r['token'] for r in persisted} == {sessions.digest(independent), sessions.digest(rotated)}

    # Revoke the old session and issue a new one in a transaction that aborts.
    try:
        with postgres_transaction(control) as store:
            aborted = sessions.issue(store, uid, previous=rotated, now=now+2)
            raise RuntimeError('intentional auth rollback')
    except RuntimeError as exc:
        if str(exc) != 'intentional auth rollback':
            raise
    with postgres_transaction(control) as store:
        assert sessions.identity(store, rotated, now=now+3)['id'] == uid
        assert sessions.identity(store, aborted, now=now+3) is None

    # Both concurrent login attempts use the same valid TOTP. Only the winner
    # can create a session in its transaction.
    code = mfa.otp(secret, now // 30)

    def totp_login(store):
        if not mfa.check(store, uid, code, now=now):
            return None
        return sessions.issue(store, uid, now=now)

    winners = [token for token in race(totp_login) if token is not None]
    assert len(winners) == 1
    with postgres_transaction(control) as store:
        assert sessions.identity(store, winners[0], now=now+1)['id'] == uid
        assert not mfa.check(store, uid, code, now=now)

    # Consumption must be rolled back if the accompanying login fails.
    try:
        with postgres_transaction(control) as store:
            assert mfa.check(store, uid, 'AUTH-RECOVERY-FIXTURE', now=now)
            raise RuntimeError('intentional recovery rollback')
    except RuntimeError as exc:
        if str(exc) != 'intentional recovery rollback':
            raise
    assert sorted(race(lambda store: mfa.check(store, uid, 'AUTH-RECOVERY-FIXTURE', now=now))) == [False, True]
    with postgres_transaction(control) as store:
        assert not mfa.check(store, uid, 'AUTH-RECOVERY-FIXTURE', now=now)
        sessions.revoke_user(store, uid)
        for token in (first, independent, rotated, aborted, *winners):
            assert sessions.identity(store, token, now=now+3) is None
    assert not control.execute('SELECT 1 FROM sessions WHERE user_id=%s', (uid,)).fetchone()
    print('PostgreSQL authentication rotation, rollback, TOTP/recovery races and revocation rehearsal passed.')

    # Use a separate synthetic account to exercise the actual enrollment service.
    import account_security as account
    enrollment_uid = control.execute(
        "INSERT INTO users(email,name,password,role) VALUES('enrollment-rehearsal@example.test','Enrollment fixture','not-a-login','client') RETURNING id"
    ).fetchone()['id']
    with postgres_transaction(control) as store:
        browser = sessions.issue(store, enrollment_uid, now=now)
        other = sessions.issue(store, enrollment_uid, now=now)
        account.start(store, enrollment_uid, browser, now)
        pending = store.one('mfa_read', enrollment_uid)
        setup_code = mfa.otp(pending['secret'], now // 30)
    try:
        with postgres_transaction(control) as store:
            assert account.enable(store, enrollment_uid, browser, setup_code, now)
            raise RuntimeError('intentional enrollment rollback')
    except RuntimeError as exc:
        if str(exc) != 'intentional enrollment rollback':
            raise
    with postgres_transaction(control) as store:
        pending = store.one('mfa_read', enrollment_uid)
        assert pending['active'] == 0 and pending['last_step'] == -1
        assert sessions.identity(store, other, now=now)
    assert not control.execute('SELECT 1 FROM mfa_recovery WHERE user_id=%s', (enrollment_uid,)).fetchone()
    results = race(lambda store: account.enable(store, enrollment_uid, browser, setup_code, now))
    codes = [result for result in results if result is not None]
    assert len(codes) == 1 and len(codes[0]) == 8
    with postgres_transaction(control) as store:
        assert store.one('mfa_read', enrollment_uid)['active'] == 1
        assert sessions.identity(store, browser, now=now)
        assert sessions.identity(store, other, now=now) is None
        assert account.revoke(store, enrollment_uid, browser, codes[0][0], 'disable', now)
        assert store.one('mfa_read', enrollment_uid) is None
        assert sessions.identity(store, browser, now=now) is None
    assert not control.execute('SELECT 1 FROM mfa_recovery WHERE user_id=%s', (enrollment_uid,)).fetchone()
    print('PostgreSQL enrollment rollback, concurrent activation and disable rehearsal passed.')

    # Owner-issued codes remain synthetic. Race two redemptions with one code.
    import access_recovery as access
    with postgres_transaction(control) as store:
        reset_browser = sessions.issue(store, enrollment_uid, now=now)
        superseded = access.issue(store, enrollment_uid, now)
        reset_code = access.issue(store, enrollment_uid, now+1)
        assert not access.redeem(store, superseded, 'fixture-password', lambda _: 'fixture-hash', now+1)
    def redeem_reset(store):
        return access.redeem(store, reset_code, 'fixture-password', lambda _: 'fixture-hash', now+2)
    assert sorted(race(redeem_reset)) == [False, True]
    with postgres_transaction(control) as store:
        assert sessions.identity(store, reset_browser, now=now+2) is None
        pending_reset = access.issue(store, enrollment_uid, now+2)
        access.change_password(store, enrollment_uid, 'fixture-changed-hash')
        assert not access.redeem(store, pending_reset, 'fixture-password', lambda _: 'fixture-hash', now+3)
    print('PostgreSQL access-code rotation, redemption race and password-change invalidation rehearsal passed.')
