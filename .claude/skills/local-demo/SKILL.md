---
name: local-demo
description: Guide first-time local application setup.
disable-model-invocation: true
---

# Local Demo

Read current repository instructions. Use synthetic data only. Preserve attended human onboarding, approved and confirmed profile, AI consent, membership, account isolation and the local-only release lock. No real client data, secret disclosure or automatic external actions.

## References
- [docs/CLAUDE_OWNER_GUIDE.md](../../../docs/CLAUDE_OWNER_GUIDE.md)
- [docs/V27_TURNKEY.md](../../../docs/V27_TURNKEY.md)

## Workflow
Follow `TURNKEY_PROMPT.md` and the V27 runbook. With permission for dependency downloads, run `python tools/turnkey.py setup --install`; then `status` and `serve` using the same tool. Have the owner privately open the credential file, never inspect or print it in Claude. Report actual local results only. No public proxy, tunnel, LAN or live data.
