---
name: product-build
description: Continue implementation and verify actual code changes.
disable-model-invocation: true
---

# Product Build

Read current repository instructions. Use synthetic data only. Preserve attended human onboarding, approved and confirmed profile, AI consent, membership, account isolation and the local-only release lock. No real client data, secret disclosure or automatic external actions.

## References
- [docs/BUILD_STATUS.md](../../../docs/BUILD_STATUS.md)
- [app.py](../../../app.py)
- [CLAUDE.md](../../../CLAUDE.md)

## Workflow
Read the latest checkpoint. Identify an unblocked high-value workstream; implement working code, additive migrations and regression tests, not a plan. Run targeted tests and `python tools/coachctl.py verify`. Update BUILD_STATUS and versioned verification evidence. Do not rebuild or archive secrets.
