# Start here — Coaching OS V26

**Owner handoff:** a functioning, private, local synthetic application; not a hosted business or authorized clinical service. Start with the demo, not with a rewrite. No provider accounts are needed for local operation. Keep all actual customer data outside this build.

## 1. Open and run

Extract the ZIP into a new folder, keeping `.claude` and `.github`. Use Python 3.13, installed from an official distribution. In the `coaching-os` directory:

```sh
python -m venv .venv
```

Activate the environment: macOS/Linux `source .venv/bin/activate`; Windows PowerShell `.\.venv\Scripts\Activate.ps1`. Then:

```sh
python -m pip install -r requirements.txt
python tools/coachctl.py demo
```

Open **http://127.0.0.1:8000**. The first start prints unique local synthetic login passwords once; save privately, never paste them into Claude. Sign in as `owner@example.test` for the business dashboard or `client@example.test` for a sample client. Use separate browser profiles for simultaneous sessions. The launcher clears external provider environment variables, uses `data/owner-demo.sqlite3`, and preserves that local database on restart. Stop with Ctrl+C; choose a different port with `--port 8001`. Do not expose the server to a network or tunnel. The app remains synthetic-only.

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

Open this same directory in Claude Code. Ask it to read `CLAUDE.md` and `docs/RELEASE_ACCEPTANCE.md`, then invoke `/verify-product`. Twelve project-local skills are included. They are instructions, not live integrations or a substitute for human review. Claude Code does not itself host the product for subscribers.

## 4. GitHub

The private destination is `https://github.com/PAB55/coaching-os`. If it is still empty, either import the accompanying Git bundle (instructions below) or use `docs/GITHUB_HANDOFF.md`. Do not use both as separate unrelated histories. Never force-push. If the remote has acquired any commits, stop and reconcile via a normal branch/PR.

```sh
git clone -b main Coaching_OS_V26_Source.bundle coaching-os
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
