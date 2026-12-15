# V29 — shared booking service and PostgreSQL concurrency rehearsal

The **existing SQLite web app is still the supported runtime**. V29 moves the actual private-session and lead discovery booking service out of `app.py` into `booking_store.py`; it is no longer duplicated between a schema test and the application. No schema change, provider integration, public ingress or production unlock is included.

## Implemented

- Fixed statement catalog with explicit dialect selection, bound parameters, named row access and PostgreSQL `RETURNING id`. Placeholder conversion is limited to fixed reviewed SQL literals. Unknown statements/dialects fail rather than attempting arbitrary SQL translation.
- Shared validation for open and future slots, correct appointment kind, pending test-checkout holds, overlapping appointment windows, current agreement acceptance, purchase ownership, payment status, remaining credits and one open lead booking. Appointment insertion, event-keyed outbox record and lead stage update use the caller's transaction.
- SQLite callers retain the existing `BEGIN IMMEDIATE` serialization. The isolated PostgreSQL rehearsal uses a single transaction-scoped advisory lock and READ COMMITTED isolation; all rehearsal writers acquire the lock before reading constraints. This serializes the competing writers, including separate slots that overlap and separate appointments competing for one credit. A database partial unique index alone would not cover these races.
- Tests exercise simultaneous booking of the same slot, overlapping different slots, two nonoverlapping slots competing for the last credit, pending checkout holds, successful booking after hold release, and rollback of both appointment and queued notification.

## Run locally (no PostgreSQL needed)

```sh
python -m pytest -q tests/test_v29.py tests/test_workflows.py tests/test_stripe_intake.py tests/test_v24.py
python tools/postgres_rehearsal.py check
python tools/coachctl.py verify
```

## Run PostgreSQL rehearsal (disposable CI only)

The existing PostgreSQL 16 service workflow now installs a rehearsal-only pinned psycopg driver and executes `tools/postgres_booking_rehearsal.py` using fixed disposable database identity on loopback. It checks for an empty fixture database, creates a new schema, runs the actual shared booking service through two independent competing connections, verifies rollback and payment-hold behavior, and drops only the schema it created. Do not run this against a shared, owner or production database. An interrupted run can leave its rehearsal schema; recreate the disposable database rather than deleting unknown data. The PostgreSQL driver is not added to ordinary local runtime dependencies. Actual PostgreSQL execution remains unverified in the authoring environment; inspect the GitHub Actions log for the exact imported commit before considering the rehearsal passed.

## Migration boundary

This is one vertical slice, not a full adapter or safe public runtime. The coarse advisory lock only protects writers that acquire it; existing intake checkout creation, cancellation, refunds, agreement changes, subscription reconciliation, owner availability updates and other writes have not been ported to PostgreSQL or the same lock protocol. The rehearsal has no HTTP identity/session layer and assumes the caller has already authenticated the participant. No PostgreSQL connection pool, data copy, production credential policy, operational migration or public proxy is implemented. Do not wire `BookingStore` into a public endpoint or change the application database URL. Continue with these steps, preserving the local runtime:

1. Port booking-adjacent mutations and test cross-operation races with the same lock protocol; consider a reviewed finer-grained lock order only after correctness is established.
2. Port other fixed statement catalogs, generated IDs, timestamps, row access, errors and migrations. Introduce a separately reviewed runtime database boundary. Run full application integration tests for both backends.
3. Add a synthetic-only migration/reconciliation rehearsal including constraints, sequences and counts; independently design real-data migration and recovery. No real records in Claude or test tooling.
4. Implement production authentication, HTTPS, secret management, monitored workers and independent security/AI evaluation. Keep mandatory onboarding, consent, emergency pause and payment authorization intact. Commercial authorization still requires attorney-reviewed scope and insurance.

No live AI, payments, messaging, hosting or real client data are needed for this work. The original one-prompt owner setup remains unchanged.
