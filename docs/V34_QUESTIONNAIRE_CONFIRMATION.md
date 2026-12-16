# V34 — shared questionnaire approval and confirmation

The local SQLite application now uses shared questionnaire approval and confirmation operations. The existing PostgreSQL adapter can rehearse the same fixed SQL statements and business validation. This does not enable PostgreSQL for production.

## Changes
- Owner role, completed attendance and scope review remain mandatory for approval.
- Approved questionnaire revision and appointment identifiers guard client confirmation.
- Goal creation, milestone inserts and the confirmation record are part of the same caller-owned transaction.
- Concurrent confirmation requests return the same goal rather than duplicating the plan.
- Shared goal creation uses explicit identity retrieval for the PostgreSQL rehearsal.
- The disposable PostgreSQL script exercises approval, confirmation rollback and concurrent confirmation.

## Verification
- 28 targeted local tests passed, including two new tests and the existing onboarding, planner, personalization, booking and connector regressions.
- Schema drift check and three owner skills / twelve supporting playbooks static validation passed.
- All 449 deterministic companion checks passed.
- Five source/test files match the SHA-256 Git blob IDs of the locally tested files.
- Full regression suite not rerun for V34; the 155-test full pass was for V33.
- PostgreSQL execution remains unverified. Prior GitHub Actions run failed during startup with no jobs; root cause not established.

## Remaining work
Migrate the profile reset/revocation and privacy cleanup operations, then subscription reconciliation and identity. The runtime is still synthetic SQLite only. Preserve the production lock, consent and payment entitlement requirements, and separate client connector. No real payments or public deployment.
