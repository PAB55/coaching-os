# V28 — PostgreSQL migration rehearsal (not the production runtime)

The local application is still FastAPI with SQLite. The purpose of this release is to reduce risk in a future PostgreSQL migration. Do not use this as a production schema migration or set a PostgreSQL URL in the current app. No owner or client database is read by the generator. It initializes a temporary empty database using the actual current source with provider flags and external database paths removed. Only catalog DDL is exported, never row data, passwords, tokens, contact information or billing records.

## Credential-free local checks

From the repository root in the existing verified Python 3.13 environment:

```sh
python tools/postgres_rehearsal.py check
python tools/postgres_rehearsal.py inventory
python -m pytest -q tests/test_v28.py
```

`check` compares the generated DDL to `deploy/postgres/schema.sql` and fails on drift. Review the difference before running `generate` (writes that file). The translator is intentionally narrow, with explicit handling for the two current lead triggers, FK dependency ordering, integer flags, bigint generated `id` columns, UTC text timestamp defaults and BYTEA. It rejects unsupported object types, unresolved references and some unreviewed dialect changes, not every invalid SQL grammar. It is not a generic translator. `inventory` reports source filenames and line numbers for SQLite-specific constructs; some date/clock matches are ordinary Python calls. It is a heuristic inventory, not a proof of completeness.

## Actual PostgreSQL rehearsal

The added GitHub Actions workflow starts a disposable PostgreSQL 16 service with fixture-only credentials. It checks generated DDL and runs `deploy/postgres/rehearsal.sql` through `psql` with ON_ERROR_STOP. The script creates a new `coaching_rehearsal` schema inside a transaction, applies DDL, tests synthetic booking exclusivity and cancellation, invalid participants, subscription uniqueness, invoice-cycle payment deduplication, lead trigger behavior, generated IDs, UTC text defaults, binary content and cascading FKs, then rolls back. CI also checks that the rehearsal schema no longer exists. The script fails if that schema already exists rather than dropping it. Run only against a fresh disposable DB, not a shared, owner or production server. No paid cloud resources are needed for CI rehearsal. The runner and PostgreSQL server were unavailable in the authoring environment; do not mark this gate passed until actual PostgreSQL CI evidence exists. The current workflow is a sequential schema constraint test, not a concurrency stress test or proof of runtime compatibility.

## Remaining backend implementation (required before public operation)

| Workstream | Engineering acceptance |
|---|---|
| Runtime DB adapter | Explicit DB interface, parameter binding, dict/index row compatibility, transaction and error mapping, safe connection pooling, per-request transaction scope. No generic regex replacement of arbitrary SQL. |
| Write transactions | Replace SQLite-wide BEGIN IMMEDIATE assumptions with explicit lock ordering, per-owner/user/slot locks and appropriate isolation/retry. Concurrency-test simultaneous bookings, overlapping slots, checkout reservations, cancellation, refunds, membership revocation, usage quotas, MFA and background workers. |
| IDs and SQL | Replace lastrowid with RETURNING where needed; explicit ON CONFLICT targets and semantics; migrate SQLite-specific functions and migration metadata. PostgreSQL text timestamps/defaults in this rehearsal are compatibility choices, not a final time-zone strategy. |
| Data migration | Define versioned migration ledger, authenticated backup, snapshot transaction, approved export, validation of source constraints, row counts, field hashes where appropriate, sequences and referential integrity, rollback and restore rehearsal. SQLite permits NULL in some text or composite primary keys that PostgreSQL forbids; detect and resolve before import. Never copy demo identities, ephemeral tokens or provider identifiers into production. No existing real-data migration is provided. |
| Production identity and privacy | TLS-only cookies, approved origin policy, MFA factor storage, audited deletion/retention workflows, role isolation and abuse controls. Synthetic email validation is not a real-data privacy scanner. |
| Deployment | Production-specific web and worker roles, service-level secret management, webhook authentication, retry/lease/reconciliation, monitoring, backup retention and independent security validation. Keep existing local loopback lock intact while implementing a separately reviewed public runtime. |
| External evidence | Real authorized synthetic AI, Stripe and email tests, independent conversational safety/security evaluation, legal approval, insurance and explicit owner launch authorization. |

The new backup, restore, private staging and turnkey setup checks reject non-synthetic or malformed addresses across `users`, `leads`, `outbox`, `suppression` and `campaign_targets`, including records inserted outside the web UI. The worker refuses to process such a database. These checks do not detect sensitive data in names, free text, uploads, or other fields; continue using fabricated fixtures exclusively. No commercial authorization is granted.
