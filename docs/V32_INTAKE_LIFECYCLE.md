# V31–V32 — Shared appointment and intake lifecycle

The SQLite synthetic application remains the only supported runtime. This change extends the shared fixed SQL catalog to cover cancellation, completion, refund bookkeeping, intake reservations, simulated intake booking and application of already verified Stripe test payments. The PostgreSQL adapter remains a disposable rehearsal, not a production backend.

## Changes
- Cancellation and completion serialize with appointment booking. Cancellation restores credits and records a refund obligation without requesting money movement.
- Repeated or conflicting transitions fail; client access is account scoped.
- Intake resets and consent withdrawal use the shared cancellation path.
- Overlapping checkout holds, duplicate intakes and duplicate payment processing are rejected or handled idempotently.
- A late payment for a cancelled, closed or elapsed appointment records a refund obligation.
- Appointment, intake profile, outbox and payment ledger updates share a transaction.
- PostgreSQL rehearsal now covers competing reservations, rollback, credit reuse, cancellation/completion and payment replay.

## Verification
- Full local regression suite: 152 passed (175.14 seconds).
- Real loopback HTTP smoke test passed: customer signup, mandatory booking, owner approval, client confirmation, simulated membership, chat, check-in, privacy withdrawal, emergency pause, and local MCP/stdio connector.
- Six changed runtime/rehearsal files and two new test files were verified against the tested local source using SHA-256 Git blob IDs.
- PostgreSQL server rehearsal was not executed locally. No live AI, Stripe, external communications, or public deployment was performed.

## Next migration boundary
Migrate availability mutations, attendance confirmation, subscription reconciliation, identity, privacy workflows, and remaining database writers to a consistently serialized backend. Run the full PostgreSQL CI rehearsal on a disposable database before considering a runtime switch. Preserve the production lock, mandatory human intake, client consent and account isolation. Commercial release still requires provider validation, production infrastructure, independent security and AI safety assessment, and legal approval.

## Repository workflow
This PR is based on the imported V30 SHA-256 main commit. The changes are applied to the existing repository without replacing history. Review CI results before merging; no force push or production deployment.
