---
name: privacy-security
description: Inspect security and privacy boundaries using synthetic tests.
disable-model-invocation: true
---

# Privacy Security

Read current repository instructions. Use synthetic data only. Preserve attended human onboarding, approved and confirmed profile, AI consent, membership, account isolation and the local-only release lock. No real client data, secret disclosure or automatic external actions.

## References
- [request_security.py](../../../request_security.py)
- [security.py](../../../security.py)
- [operations.py](../../../operations.py)
- [docs/COMPLIANCE.md](../../../docs/COMPLIANCE.md)

## Workflow
Review request bounds, session and role checks, consent, cross-account access, encrypted conversation tokens, deletion and provider configuration. Use synthetic fixtures, negative controls and `python tools/coachctl.py verify`. Report evidence, severity and unresolved risks. Do not read real databases, bypass permissions or claim an independent audit.
