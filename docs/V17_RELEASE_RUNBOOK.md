# V17 local release-candidate runbook

This is a release candidate for **local synthetic evaluation only**, not commercial launch. Preserve the mandatory booked and attended human intake, approved questionnaire, client confirmation, AI consent and verified membership gates. Do not expose the loopback server through a reverse proxy, tunnel, public container port or LAN. No real clients, credentials, payments or sensitive data.

## Clean local setup

Use Python 3.13 (verified 3.13.5), create a virtual environment, activate it for your OS, and run:

```sh
python -m pip install -r requirements.txt
python -m pip check
python app.py init
python release_check.py
python smoke_local.py
python app.py run
```

Open `http://127.0.0.1:8000`. Keep the randomly generated synthetic passwords printed by `init` privately; never paste them into a chat or commit them. Use a different `COACH_DB` path for a clean test. The preflight is read-only and checks exact direct dependency versions, database integrity/foreign keys, synthetic accounts and external-provider modes. It reports owner MFA coverage; it does not require MFA to pass a local sandbox check. Its production_ready field is always false. A passing result is not a vulnerability audit. The supplied environment contains an unrelated moviepy/Pillow conflict; use an isolated venv.

`smoke_local.py` uses a disposable database and subprocess, strips provider environment settings and does actual loopback HTTP requests. Optional browser check: install Playwright separately (`python -m pip install playwright==1.57.0` and `python -m playwright install chromium`), then run `python smoke_local.py --browser`. Alternatively set `CHROMIUM_PATH` to the local installed executable. Browser smoke exercises desktop owner login/readiness and mobile client login/initial appointment booking; this environment blocks Chromium loopback navigation, so run on an authorized local machine. No live provider calls.

## Hardening

- `request_security.py` bounds form bodies during streaming and validates declared lengths before reading; invalid or truncated requests receive 400, oversized 413. Existing webhook and file upload streaming limits remain.
- All CSRF text comparisons reject malformed non-ASCII and oversized values instead of throwing. Existing password, OTP and webhook signature verification remain separate.
- Server accepts actual loopback peers with local hosts; the in-process TestClient fixture uses its own explicit peer/host pair. The standard CLI disables proxy header trust and caps concurrent requests. Do not launch via a generic `uvicorn` invocation or expose through a proxy. This is not a production perimeter or comprehensive DoS mitigation.
- Security headers also cover guard-denied responses. Browser microphone remains allowed only for the same origin; camera and geolocation disabled. TLS, Secure cookies, public-origin policy, vault, distributed limits and production identity are not implemented.

## Release gates (unresolved)

1. Test actual authorized synthetic AI, Stripe, email and video integrations; reconcile against independent provider records. No real customer data.
2. Run the full real browser and device workflows; verify browser-based voice, installation and accessibility.
3. Independent held-out conversational usefulness and adversarial safety evaluation. 449 deterministic checks are not a live model safety certification.
4. Design production network/identity/TLS, database migration, secrets management, retention, backups, incident response and monitored workers. Audit dependency tree in an isolated environment; direct pins are not a complete supply-chain lock.
5. Obtain qualified NY legal review of services, credential wording, questionnaire, AI disclosures, crisis protocols, privacy, terms, billing, marketing and insurance. No disclaimer or release check guarantees liability protection.
6. Only after independent approval and separate production implementation may commercial release be considered. The existing lock is intentional; do not remove it to demo features.
