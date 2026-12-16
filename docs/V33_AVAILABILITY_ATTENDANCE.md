# V33 — shared availability and attendance lifecycle

This increment extends the SQLite application and the disposable PostgreSQL rehearsal through the same fixed SQL catalog and transaction service.

## Changes
- Validate an entire recurring availability series before writing any slots. Check existing availability, appointments, checkout holds and unsettled payment references.
- Reopen compatible withdrawn slots with a guarded update, preserving their identifiers.
- Route owner availability withdrawal through the shared booking service.
- Require the owner to confirm attendance only after the booked session has ended; use a guarded booked-to-completed transition.
- Add local regression cases for atomic recurring series validation, concurrent withdrawal versus booking and concurrent attendance confirmation versus cancellation.
- Extend the disposable PostgreSQL rehearsal with both concurrent transition checks.

## Verification and limitations
- 24 targeted SQLite regression tests passed, including three new cases.
- 449 offline deterministic companion checks passed; three owner skills and twelve supporting playbooks passed static checks.
- Four changed source/rehearsal files and the new test file were verified against the local SHA-256 Git blob IDs.
- PostgreSQL server execution remains unverified. The prior GitHub Actions run failed during startup without executing jobs; the root cause has not been established.
- Production runtime remains SQLite-only and synthetic. Do not enable live transactions, public deployment or provider integration based on this rehearsal.

## Next migration boundary
Migrate remaining onboarding profile approval and consent transitions, subscription reconciliation, identity and privacy writers. Prove the complete transaction lifecycle on a disposable PostgreSQL server before switching the runtime. Preserve mandatory human intake, account isolation, commercial release locks and the three consolidated owner skills.
