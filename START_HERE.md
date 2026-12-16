# Start here — Coaching OS 0.43.0

**Give Claude Code the prompt in [`TURNKEY_PROMPT.md`](TURNKEY_PROMPT.md).** It guides setup and operation of the existing application. This is a private synthetic product, not a commercially authorized service. No provider accounts are required for the local setup. Do not enter real customer information.

## 1. Open and run

Extract the ZIP into a clean private folder including `.claude` and `.github`. Open `coaching-os` in Claude Code. Paste the complete prompt. With Python 3.13 and your permission to download dependencies, Claude can run:

```sh
python tools/turnkey.py setup --install
python tools/turnkey.py status
python tools/turnkey.py serve
```

Open **http://127.0.0.1:8000**. Read `.coaching-turnkey/demo-credentials.json` yourself in a private local editor; do not paste its contents into Claude. Sign in as `owner@example.test` or `client@example.test`. The new setup does not print generated passwords. The private demo and status persist across restarts. Stop with Ctrl+C. See [the turnkey runbook](docs/V27_TURNKEY.md) for troubleshooting, security limits and subsequent startup. The older demo commands are separate developer workspaces.

## 2. Take the product tour

| Workspace | Try this |
|---|---|
| Owner / Workspace | Review leads, packages, recorded expenses and dashboard |
| Owner / Calendar | Add weekly availability for four, eight or twelve weeks; withdraw an unused slot |
| Owner / Growth | Review a proposed internal follow-up queue; do not send messages |
| Client / Initial session | Book a synthetic slot; AI remains locked before completed onboarding |
| Owner / Intake queue | Save structured questionnaire; confirm attendance only after the scheduled time has elapsed |
| Client / Initial session | Confirm the prepared profile |
| Client / AI companion | Review terms; activate a simulated membership; ask for practical help |
| Client / My development | Record a check-in, complete milestones, review roadmap and learning programs |
| Owner / Learning programs | Draft educational lessons, preview and publish a synthetic version |
| Owner / Business assistant | Preview educational copy and model profitability |
| Owner / Business intelligence | Inspect aggregate synthetic payments and expenses |
| Owner / Operations and Security | Review readiness and MFA; pause or resume companion chat using the owner password; see recovery documentation |

For a credential-free automated demonstration of the complete onboarding journey without waiting for a scheduled appointment, run `python smoke_local.py` from a separate terminal. It uses a disposable database and simulated elapsed appointment time; it does **not** change your demo database or bypass access gates in the application.

## 3. Use Claude Code

Open this same directory in Claude Code. Ask it to read `CLAUDE.md` and `docs/RELEASE_ACCEPTANCE.md`, then ask it to verify the product. Three project-local skills route to twelve supporting playbooks. They are instructions, not live integrations or a substitute for human review. Claude Code does not itself host the product for subscribers.

## 4. GitHub

The private destination is `https://github.com/PAB55/coaching-os`. If it is still empty, either import the accompanying Git bundle (instructions below) or use `docs/GITHUB_HANDOFF.md`. Do not use both as separate unrelated histories. Never force-push. If the remote has acquired any commits, stop and reconcile via a normal branch/PR.

```sh
git clone -b main Coaching_OS_V30_Source.bundle coaching-os
```

Use the bundle from the directory where it was downloaded; the ZIP is a separate alternative. After cloning, enter `coaching-os`, inspect the files, then run:

```sh
git remote set-url origin https://github.com/PAB55/coaching-os.git
python tools/repo_audit.py
git ls-remote origin
git push -u origin main
```

Use normal GitHub authentication. If `git ls-remote origin` reports any refs, do not push this unrelated history. No actual credentials, database, or customer records belong in Git. See the release acceptance guide for what must happen before real customers can sign up. For offline credential configuration status, run `python provider_preflight.py`; see `docs/V25_LAUNCH_VALIDATION.md` before any authorized external test.

## Optional private Linux staging

Use `docs/V26_PRIVATE_STAGING.md` for the persistent service and optional Docker deployment. It is synthetic only and requires a dedicated private host. The normal owner demo remains the simplest way to explore on your own computer.

## Database migration readiness (technical work for Claude)

V28 includes a PostgreSQL schema rehearsal, schema-drift check and compatibility inventory. The existing product still uses SQLite. Claude should review [the migration runbook](docs/V28_POSTGRES_REHEARSAL.md) before any authorized infrastructure change. You do not need PostgreSQL to explore the local product.

V29 additionally shares the booking service with a PostgreSQL rehearsal. See [V29 booking migration](docs/V29_BOOKING_MIGRATION.md). The local owner workflow is unchanged.


V30 adds a local read-only MCP connector rehearsal and a separate client-only `/companion` skill in `client-distribution/companion/`. The three owner skills remain unchanged. Read `docs/V30_CLIENT_CONNECTOR.md` (or `V30_CLIENT_CONNECTOR.md` from this docs directory). No actual Claude or ChatGPT account linking, public OAuth, production backend or host approval has been completed. Never expose the loopback demo publicly. Verify with `python -m pytest -q tests/test_v30.py` and `python smoke_local.py`.


V31–V32 share appointment cancellation/completion, refund bookkeeping, intake reservations, and verified Stripe test payment application with the PostgreSQL rehearsal. See `docs/V32_INTAKE_LIFECYCLE.md`. Local SQLite synthetic operation remains the only supported runtime; PostgreSQL rehearsal, actual provider validation and commercial release remain gated. The three owner skills and separate read-only client connector remain unchanged.
