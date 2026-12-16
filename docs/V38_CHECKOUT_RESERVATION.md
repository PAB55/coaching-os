# V38 — shared membership checkout reservation

Test-mode membership checkout reservation now uses the shared transaction catalog. The reservation validates authenticated client role and region, completed and confirmed intake, current consent, explicit billing confirmation and expected amount. It prevents another unsettled subscription order before making a provider call. The existing route retains the service pause check under the writer lock. A concurrent duplicate request fails with 409; withdrawal prevents a new reservation. Existing SQLite runtime only.

Verification: 11 targeted membership, reconciliation and privacy tests passed, including a new concurrent reservation and withdrawal test. Three changed code/test files matched local SHA-256 Git blob IDs. PostgreSQL server execution, complete regression suite and GitHub CI not verified. No live provider calls or deployment. Next: shared entitlement reads, webhook mapping and remaining runtime writers.
