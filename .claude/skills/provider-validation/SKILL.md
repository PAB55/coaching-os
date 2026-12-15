---
name: provider-validation
description: Prepare explicitly authorized synthetic AI, payment and communications tests.
disable-model-invocation: true
---

# Provider Validation

Read current repository instructions. Use synthetic data only. Preserve attended human onboarding, approved and confirmed profile, AI consent, membership, account isolation and the local-only release lock. No real client data, secret disclosure or automatic external actions.

## References
- [provider_preflight.py](../../../provider_preflight.py)
- [V25 launch validation](../../../docs/V25_LAUNCH_VALIDATION.md)
- [evaluate_provider.py](../../../evaluate_provider.py)
- [docs/STRIPE_TEST_RUNBOOK.md](../../../docs/STRIPE_TEST_RUNBOOK.md)
- [docs/STRIPE_MEMBERSHIP_RUNBOOK.md](../../../docs/STRIPE_MEMBERSHIP_RUNBOOK.md)
- [docs/V14_RUNBOOK.md](../../../docs/V14_RUNBOOK.md)

## Workflow
Default to offline review. List missing configuration and test scenarios. Never inspect or echo secrets. No external calls without explicit authorization of exact test, synthetic credentials, destination and spend cap. Owner configures keys privately. No live billing keys or customer data. AI turn limit is not a dollar cap; use external budget controls. Record actual results separately from mocks.

Run `python provider_preflight.py` first (no network). An authorized, separately selected `--probe` provides narrow connectivity evidence, not a checkout, inbox delivery, independent safety evaluation or production approval. Never paste a credential into the chat or a report.
