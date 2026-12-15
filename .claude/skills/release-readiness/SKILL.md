---
name: release-readiness
description: Assess local verification evidence and independent launch requirements.
disable-model-invocation: true
---

# Release Readiness

Read current repository instructions. Use synthetic data only. Preserve attended human onboarding, approved and confirmed profile, AI consent, membership, account isolation and the local-only release lock. No real client data, secret disclosure or automatic external actions.

## References
- [release_check.py](../../../release_check.py)
- [docs/V17_RELEASE_RUNBOOK.md](../../../docs/V17_RELEASE_RUNBOOK.md)
- [docs/COMPLIANCE.md](../../../docs/COMPLIANCE.md)

## Workflow
Run `python tools/coachctl.py verify`. Review tests and optional browser evidence. List actual provider verification, independent AI safety and quality, privacy/security, production infrastructure, legal scope/credential wording, insurance and incident response as separate gates. Mark verified, failed or unverified. Local green tests never authorize production.
