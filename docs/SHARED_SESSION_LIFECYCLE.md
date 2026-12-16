# Shared session lifecycle

This increment moves session lookup, creation, rotation, single-session revocation and password-change account revocation onto the existing fixed SQL catalog used by the SQLite runtime and PostgreSQL rehearsal. No new database schema or cookie changes are required.

A successful password/MFA login rotates only the browser's previous token in the same writer transaction. Other devices stay signed in. Failed insertions roll back rotation. Tokens have a fixed URL-safe shape and are stored only as SHA-256 digests; the eight-hour expiration is unchanged. Existing security and MFA routes retain their current transaction behavior.

The three added local regression tests cover hash storage, exact expiry, malformed token rejection, account-wide revocation, transaction rollback, login rotation and HTTP replay. PostgreSQL catalog execution, full regression and actual mobile HTTPS authentication remain unverified. No remote exposure, production unlock, real client records or live providers.

Next: exercise the session service against disposable PostgreSQL, port MFA and account-wide security changes under the same writer contract, and separately design HTTPS origin/cookie and trusted-ingress policy before a hosted pilot.
