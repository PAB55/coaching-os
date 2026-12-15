---
name: verify-product
description: Run isolated regression tests and actual local HTTP checks.
disable-model-invocation: true
---

# Verify Product

Read current repository instructions. Use synthetic data only. Preserve attended human onboarding, approved and confirmed profile, AI consent, membership, account isolation and the local-only release lock. No real client data, secret disclosure or automatic external actions.

## References
- [tools/coachctl.py](../../../tools/coachctl.py)
- [docs/V17_RELEASE_RUNBOOK.md](../../../docs/V17_RELEASE_RUNBOOK.md)

## Workflow
Run `python tools/coachctl.py verify` from the repository root. It strips provider settings and uses disposable synthetic databases. Report actual pytest totals, offline companion score and HTTP results separately. Optionally run `python tools/coachctl.py browser` if installed. Never represent deterministic checks as independent safety evaluation.
