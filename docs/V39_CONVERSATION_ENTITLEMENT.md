# V39 — conversational time constraints and verified entitlement reads

The reviewed local companion recognizes additional explicit time-limited requests and compound follow-ups, including curly apostrophes. It bounds suggested work to the actual available minutes and avoids asking clients to do multiple tasks in a one-minute window. No new transcript storage or external provider calls. This is deterministic language handling, not a validated general-purpose generative companion.

Membership reads use the shared SQL catalog and favor the single nonterminal order. Entitlement requires current consent, completed confirmed intake, matching profile revision, current paid period, nonfuture fresh verification, and a valid invoice matching the verified amount and period. Access fails closed if evidence is missing. Cancellation retains valid paid access until expiry while disabling renewal.

Verification: 18 targeted local tests passed, including six new test cases. 449/449 offline deterministic companion checks, schema check and three owner skill checks passed. Four changed source/test files matched local SHA-256 Git blob IDs. No live providers, PostgreSQL server execution, full regression or commercial release. Previous GitHub Actions startup failure remains unresolved.
