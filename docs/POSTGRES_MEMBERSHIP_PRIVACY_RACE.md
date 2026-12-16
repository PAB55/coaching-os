# PostgreSQL subscription privacy-race rehearsal

This extends the V40 disposable PostgreSQL rehearsal with the actual shared membership and privacy services. It adds checks that a failed withdrawal rolls back subscription state, invoice evidence, consent and access; a concurrent withdrawal and reconciliation cannot restore access; replay of the old generation is fenced; and a new verified snapshot remains revoked while billing evidence is preserved.

The concurrent race accepts either legitimate serialization. Existing SQLite tests cover deterministic stale-generation rejection. This is additional test coverage, not a runtime migration or a claim of production readiness. Run the existing PostgreSQL rehearsal against a fresh disposable database and record the exact head SHA, output and exit status. No real data, live provider calls, deployment or production unlock.

At authoring time the PostgreSQL server and GitHub runner were unavailable. Actual PostgreSQL execution and the complete regression suite remain mandatory before merge.
