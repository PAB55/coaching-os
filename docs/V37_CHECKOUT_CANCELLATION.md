# V37 — shared cancellation and checkout identity

Test-mode membership cancellation and checkout-session binding now use the shared writer catalog. Repeated cancel requests do not increment the generation again; the first request fences older provider snapshots. Late verified checkout identities are recorded for reconciliation, without reopening canceled access. A mismatched checkout identity is rejected.

Verification: 10 targeted SQLite tests passed, including one new cancellation/mapping regression. Three changed code/test files matched local SHA-256 blob IDs. Schema drift (66 tables, 9 indexes, 2 triggers) and three owner skills static checks passed. Full regression, PostgreSQL execution and GitHub CI remain outstanding. No live provider calls or public deployment.

Next: shared checkout reservation, membership entitlement reads, remaining identity and data access migrations. Keep the production lock intact.
