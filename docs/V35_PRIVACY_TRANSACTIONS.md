# V35 — shared companion privacy transactions

Local SQLite intake reset, owner profile revocation and client consent withdrawal now use one shared, account-scoped transaction. The disposable PostgreSQL rehearsal exercises the same logic. No production database switch is made.

## Semantics
- Owner-only revocation and account-scoped client reset/withdrawal.
- Reset removes the intake-generated goal and personalization/engagement data, but retains unrelated goals and consent. Full withdrawal also removes all companion goals and consent.
- Both paths invalidate connector tokens, mark unresolved Stripe membership and intake cancellation obligations, disable simulated renewal, and suppress queued companion reminders.
- Booked intake cancellation and refund bookkeeping are atomic with local cleanup. A competing verified payment leaves a refund obligation rather than an active intake.
- Billing and rate-limit records are retained. No provider cancellation/refund request is sent by this transaction. Existing paid demo periods are retained but access requires valid intake and consent.
- Repeated local withdrawal does not duplicate the Stripe revocation generation change if already fully revoked.

## Verification
- 3 new tests passed; 21 existing targeted regressions passed (24 total).
- 449/449 deterministic companion checks; 66-table schema drift and owner-skill static checks passed.
- Five changed code/test files matched local SHA-256 Git blob IDs.
- Full regression not rerun for V35. PostgreSQL execution and successful GitHub Actions remain outstanding. This is not independent security/privacy certification, full account deletion, or a live cancellation/refund.

## Next
Migrate subscription reconciliation, including generation fencing and invoice mapping, then identity and remaining runtime writers. Preserve synthetic-only operation and production lock.
