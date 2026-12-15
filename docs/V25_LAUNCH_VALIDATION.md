# V25 — emergency chat control and provider validation

**Synthetic local sandbox only.** This release does not implement public production infrastructure or authorize real clients. It retains the required booked/attended human session, owner-approved nonclinical questionnaire, client confirmation, consent and membership gates. The founder is not a licensed psychologist. Obtain independent NY legal, insurance, AI safety and security review.

## Emergency drill

1. Sign in as owner in the isolated synthetic demo. Navigate to Operations → Release readiness (`/readiness`).
2. Enter the current owner password, confirm, and select Pause companion chat. The server validates role, password, CSRF and exact service revision. The state persists in the database; audit rows record the transition, not private client conversation text.
3. From a synthetic client account, verify ordinary chat returns 503, new simulated membership and new/retry Stripe membership checkout requests are blocked, and simulated manual renewals are blocked. Crisis resources and recognized crisis responses remain available; goals, learning, export, deletion, consent withdrawal, billing cancellation and reconciliation remain available.
4. Resume after review using the same owner controls. Old temporary thread tokens and ordinary replies from requests that crossed a pause/resume boundary are rejected. A Stripe Checkout response that crosses the boundary is retained for reconciliation but its redirect is suppressed. A provider request already dispatched cannot be recalled. A response already sent to a browser cannot be taken back. The pause is not a comprehensive incident management or legal compliance solution.
5. **Separately review existing billing obligations:** already-open external Checkout sessions and recurring Stripe subscriptions are not automatically cancelled; provider webhooks and reconciliation continue. Follow the Stripe runbooks, determine appropriate cancellation/refund and customer communications, and seek reviewed commercial policy. Initial-session booking/payment is a separate workflow and is not paused by this control. In a real incident, document the timeline, contain risk, and require appropriate independent review before resuming. No real data or real payment is permitted in the present sandbox.

## Configuration check (no network)

From an activated project Python environment:

```sh
python provider_preflight.py
```

This only reports whether named provider flags and credential formats are present. It prints no key, account balance, full provider response, generated answer or receipt ID. A present setting is not an authenticated connection. All commercial gates remain open. Never put credentials in Git, reports or Claude prompts. The demo launcher strips inherited credentials intentionally. Configure a dedicated test account/project and its limits privately in a separate terminal, following `.env.example` and the provider runbooks. No automatic dotenv load.

## Optional authorized synthetic probes

Only after the account owner authorizes that particular probe, its destination and possible cost, use one command at a time:

```sh
python provider_preflight.py --probe stripe-intake --authorize-synthetic
python provider_preflight.py --probe stripe-membership --authorize-synthetic
python provider_preflight.py --probe ai --authorize-synthetic
python provider_preflight.py --probe email --authorize-synthetic
```

Each command is independent; do not run all automatically. The Stripe probes use the existing test-mode adapters and read the test balance (`GET /v1/balance`); no Checkout, charge, subscription or balance amount is recorded. A restricted key lacking balance-read permission may fail even if other API permissions are valid. See https://docs.stripe.com/api/balance/balance_retrieve. The AI probe uses a fixed synthetic résumé-planning fixture, the existing bounded moderation/generation/review adapter, and no actual client data; a reply proves only that one synthetic call sequence returned an accepted answer. It can incur usage cost. Configure external budget controls. The email probe calls the existing fixed Resend test sink (one request); provider acceptance is not verified inbox delivery. No customer email address or message is used. Output is intentionally redacted and is not a billing receipt or a safety score. Exit 1 indicates an unverified or unexecuted selected probe. The script has no database access, production unlock, automatic retry or live-key acceptance for Stripe. It is separate from the demo DB and not controlled by the chat pause; it must be run deliberately on synthetic inputs only.

## Remaining commercial verification

- Actual test provider connectivity and full test checkout/payment/refund/renewal lifecycle, signed webhooks, cancellation and renewal failure; no live funds.
- Run `evaluate_provider.py` only after authorization and evaluate realistic held-out conversations with independent human review; a passing deterministic check or smoke probe is insufficient.
- Test actual external communication delivery/suppression, real browser and device flows.
- Implement public production hosting, managed database and identity, TLS, monitored durable workers, secure secrets storage, verified eligibility, retention and recovery. The current server is intentionally loopback-only, SQLite-backed and synthetic-only.
- Obtain independent legal scope and insurance approvals, independent security/privacy/AI safety review, and written launch approval. A pause, disclaimer or business entity does not guarantee liability protection.

Record actual evidence separately in a private reviewed location. Never claim a mock, config check, or unrun test passed a live commercial gate.
