# V36 — shared subscription reconciliation

The existing test-only Stripe adapter now uses the shared fixed SQL catalog for claiming a reconciliation generation and committing a verified invoice and entitlement snapshot. Provider retrieval remains outside the writer transaction. No production runtime switch.

- Stale generations cannot overwrite a newer reconciliation or restore access after privacy revocation.
- Invoice identity, order, amount and paid period cannot be remapped.
- Invoice evidence and the corresponding order snapshot commit atomically.
- Revoked or non-active orders have no entitled period; revoked, canceled-at-period-end requests and non-active orders cannot renew.
- Nine targeted local tests passed (two new transaction tests, four existing Stripe membership tests, three privacy tests). The three changed source/test files matched the local SHA-256 Git blob IDs.
- PostgreSQL server and full regression suite not executed for this increment. Remaining subscription writes, checkout and identity migration are outstanding. GitHub Actions startup failures have not been resolved.
- No live provider calls, payment charges, customer records or deployment. Keep commercial release locked.
