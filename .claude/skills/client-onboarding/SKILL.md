---
name: client-onboarding
description: Exercise required attended intake, questionnaire and AI entitlement workflow.
disable-model-invocation: true
---

# Client Onboarding

Read current repository instructions. Use synthetic data only. Preserve attended human onboarding, approved and confirmed profile, AI consent, membership, account isolation and the local-only release lock. No real client data, secret disclosure or automatic external actions.

## References
- [onboarding.py](../../../onboarding.py)
- [personalization.py](../../../personalization.py)
- [docs/STRIPE_TEST_RUNBOOK.md](../../../docs/STRIPE_TEST_RUNBOOK.md)
- [docs/STRIPE_MEMBERSHIP_RUNBOOK.md](../../../docs/STRIPE_MEMBERSHIP_RUNBOOK.md)

## Workflow
Use synthetic accounts. Book initial session, verify payment mode, confirm attendance, complete practical questionnaire, approve, have client confirm, accept AI terms and verify membership. Test cancellation, missing consent, expired access and failed payment. Never bypass a gate or mark real attendance on the owner’s behalf. No diagnostic or mental health data.
