# Shared session lifecycle

This increment moves session lookup, creation, rotation, single-session revocation and password-change account revocation onto the existing fixed SQL catalog used by the SQLite runtime and PostgreSQL rehearsal. No new database schema or cookie changes are required.

A successful password/MFA login rotates only the browser's previous token in the same writer transaction. Other devices stay signed in. Failed insertions roll back rotation. Tokens have a fixed URL-safe shape and are stored only as SHA-256 digests; the eight-hour expiration is unchanged. Existing security and MFA routes retain their current transaction behavior.

The three added local regression tests cover hash storage, exact expiry, malformed token rejection, account-wide revocation, transaction rollback, login rotation and HTTP replay. PostgreSQL catalog execution, full regression and actual mobile HTTPS authentication remain unverified. No remote exposure, production unlock, real client records or live providers.

Next: exercise the session service against disposable PostgreSQL, port MFA and account-wide security changes under the same writer contract, and separately design HTTPS origin/cookie and trusted-ingress policy before a hosted pilot.

## MFA consumption follow-up

TOTP and recovery verification now use the fixed database catalog. TOTP consumption compares the previously read enrollment and last-used step; a stale read cannot consume a code twice. Recovery deletion requires the same active enrollment. Isolated SQLite harness tests cover the RFC vector, replay, enrollment replacement, rollback and malformed inputs. The full HTTP suite and PostgreSQL execution remain required. MFA enrollment, secret vaulting, HTTPS and remote ingress are not completed by this change.

## PostgreSQL authentication rehearsal

The disposable database rehearsal now invokes the shared session and MFA code with actual PostgreSQL transactions. It verifies token rotation, independent devices, expiration, hash-only persistence, rollback, competing TOTP login attempts, recovery-code rollback and competing consumption, and account-wide revocation. This is synthetic test coverage only. The tests have not been executed on PostgreSQL; CI startup failure persists. No changes to production ingress, cookie policy or MFA enrollment are implied.

## V42 account security transactions

MFA enrollment, activation, one-time recovery-code creation, other-device revocation, connector revocation and audit events now use the fixed SQL catalog. Password verification and abuse limits remain in the HTTP route, and each mutation rechecks the initiating session under the existing writer transaction. Activation preserves that session; revoke/disable removes every session. An expired setup fails closed. Existing sandbox scope and schema are unchanged. Three regression cases cover enrollment, expiry, replay/revocation and activation rollback. Actual full application and PostgreSQL execution are required before release. No external ingress, production identity or secret vault is enabled.

## V43 access recovery

Client access-code issue, replacement, redemption, password mutation and session/connector revocation share the fixed SQL transaction catalog. Ordinary client password changes invalidate pending recovery codes. Redemption failures commit a loopback-wide 12-attempt/5-minute fixed-window budget. Existing MFA enrollment is deliberately preserved, and owner resets are not supported. This is a synthetic local recovery workflow, not remote identity proofing or a production account-recovery policy. An isolated SQLite harness passed 11 checks against hash-matched copies of access_recovery.py and session_store.py, using the reviewed SQL subset and a minimal adapter. The repository HTTP tests and PostgreSQL scenarios remain unexecuted; full suite and actual PostgreSQL evidence remain required.
