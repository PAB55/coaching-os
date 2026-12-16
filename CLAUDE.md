# Coaching OS — Claude Code project instructions (V30)

Continue the existing FastAPI/SQLite application. **Never replace it with a scaffold.** It is an implemented loopback-only, synthetic-data product; not a commercial release. The founder has a PsyD but no psychologist license. Her business must not depend on obtaining a license. Do not imply licensure, provide clinical services, collect health information, or guarantee liability protection. New York legal review of scope, credential wording, marketing, questionnaire, AI disclosures, crisis protocol, agreements, privacy and insurance is required before launch.

## First actions

- When the owner pastes `TURNKEY_PROMPT.md`, use `tools/turnkey.py setup --install` (after permission to download), `status`, then `serve`. See `docs/V27_TURNKEY.md`. Do not inspect `.coaching-turnkey/demo-credentials.json` or its database. The owner reads her own local passwords. This is an isolated synthetic demo with no public launch or external services. Never report a skipped, failed or stale setup as verified.

- V26 implements private Linux staging with automatic local background processing, a persistent restricted data directory, exclusive runtime lock and health probe. Read `docs/V26_PRIVATE_STAGING.md` before running the service or container. This is not public deployment; do not expose it to a public proxy or real customers. Docker CI is configured, not yet verified.

- Begin with `START_HERE.md` and `docs/RELEASE_ACCEPTANCE.md`. V25 adds the owner-controlled emergency chat pause, in-flight reply rejection, new membership checkout restrictions, and a redacted opt-in provider preflight. V24 scheduling and complete real-loopback synthetic customer journey remain. Read `docs/V25_LAUNCH_VALIDATION.md`. `python tools/coachctl.py demo` launches an isolated owner demo with all provider modes stripped. Do not confuse the verified local demo with a finished hosted commercial service.

- Read `docs/CLAUDE_OWNER_GUIDE.md` for setup, `docs/BUILD_STATUS.md` for current features, `docs/COMPLIANCE.md` and `docs/ARCHITECTURE.md` for constraints. The original directive is a target, not completion evidence; historical handoffs are preserved in `docs/CLAUDE_HISTORY_V1_V21.md`.
- Run `python tools/coachctl.py verify` on disposable synthetic fixtures before claiming verification. Use `python tools/coachctl.py quick` for V22-specific checks, or `python tools/coachctl.py browser` for optional real browser tests. Never report unexecuted tests as passed.
- Project-local skills are in `.claude/skills/`. Use `/technology` for implementation and verification, `/clients` for client workflows, and `/business` for business operations. Select automatically when relevant; the 12 detailed playbooks remain in docs/claude-playbooks. They do not grant permissions or replace server-side controls.

## Invariants

- Mandatory booked and attended human personalization session, owner-approved nonclinical questionnaire, client confirmation, AI consent, verified eligible membership and account isolation before companion access.
- Preserve payment/provider test-mode separation, webhook verification, cancellation and consent revocation, request bounds, CSRF, role and session controls. Never unlock access via redirect alone.
- AI must be warm, practical and honest about its identity; no diagnosis, treatment, simulated human friendship or dependency. Client-controlled structured memory and encrypted ephemeral conversation context; no raw database chat transcripts. Independently evaluate live conversation quality and safety before commercial use.
- Never read real client records or secrets into Claude, expose the server publicly, disable permissions, enable production, send messages, charge customers or call external providers without explicit authorization and required independent review. Provider tests are synthetic only with separate test credentials and spend controls.
- Preserve owner-only aggregate analytics; simulated funds are not income, current entitlement is not historical retention, and acquisition proxies are not causal CAC. All candidate prices/copy require review.
- V22 growth queue previews up to 25 eligible opted-in leads in a current actionable stage for at least two days with no existing open task. Exact snapshot confirmation creates internal tasks, not messages. Stage-event deduplication, consent recheck, owner authentication and CSRF must remain. Confirmation also suppresses the legacy once-per-lead follow-up reminder to prevent a second task. Preserve this compatibility.

## V28 database migration foundation

Read `docs/V28_POSTGRES_REHEARSAL.md`. `python tools/postgres_rehearsal.py check` checks deterministic schema drift; `inventory` locates SQLite-specific code. The PostgreSQL CI workflow applies generated DDL and synthetic constraint fixtures in a rolled-back transaction. It has not been executed against a PostgreSQL server in the authoring environment. Runtime migration, concurrency validation, production identity, HTTPS, and independent review are still required. Do not deploy rehearsal SQL to a real database. The full backup, setup and staging checks now reject non-synthetic addresses in users, leads, outbox, suppression and campaign targets.

## V29 shared booking migration

Read `docs/V29_BOOKING_MIGRATION.md`. The actual SQLite booking path now shares a fixed SQL catalog and transaction-aware business logic with a disposable PostgreSQL rehearsal. CI is configured for real competing connections; actual PostgreSQL execution is not yet verified. Preserve the current SQLite write transaction and do not route production traffic to the rehearsal.

## Current priorities

Actual authorized synthetic AI/Stripe/email tests; independent held-out conversational quality and safety evaluation; real browser and device validation; production identity, TLS, database, monitored workers and security/privacy review; legally reviewed scope and insurance. Improve real-time voice, client-controlled memory, lifecycle analytics and growth without weakening gates. No credentials or launch approval are bundled.

Implement working code and additive migrations, add negative and positive regression tests, record exact evidence and limitations in BUILD_STATUS and a versioned verification file. Keep the owner guide and skills current. Archive source only, not databases, secrets, caches or generated login credentials. Do not push or deploy without permission.

## V23 GitHub and growth
Read `docs/GITHUB_HANDOFF.md` for private repository import and branch/PR workflow. Never commit databases, private data or credentials. Run `python tools/repo_audit.py` after staging; it is a limited heuristic, not a privacy or security certification. Growth aging and recent inquiry cohorts use recorded events, not causal attribution or reconstructed history. No automatic outreach.


V30 adds a local read-only MCP connector rehearsal and a separate client-only `/companion` skill in `client-distribution/companion/`. The three owner skills remain unchanged. Read `docs/V30_CLIENT_CONNECTOR.md` (or `V30_CLIENT_CONNECTOR.md` from this docs directory). No actual Claude or ChatGPT account linking, public OAuth, production backend or host approval has been completed. Never expose the loopback demo publicly. Verify with `python -m pytest -q tests/test_v30.py` and `python smoke_local.py`.


V31–V32 share appointment cancellation/completion, refund bookkeeping, intake reservations, and verified Stripe test payment application with the PostgreSQL rehearsal. See `docs/V32_INTAKE_LIFECYCLE.md`. Local SQLite synthetic operation remains the only supported runtime; PostgreSQL rehearsal, actual provider validation and commercial release remain gated. The three owner skills and separate read-only client connector remain unchanged.
