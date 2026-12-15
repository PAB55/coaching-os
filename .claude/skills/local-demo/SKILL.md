---
name: local-demo
description: Guide first-time local application setup.
disable-model-invocation: true
---

# Local Demo

Read current repository instructions. Use synthetic data only. Preserve attended human onboarding, approved and confirmed profile, AI consent, membership, account isolation and the local-only release lock. No real client data, secret disclosure or automatic external actions.

## References
- [docs/CLAUDE_OWNER_GUIDE.md](../../../docs/CLAUDE_OWNER_GUIDE.md)
- [docs/V17_RELEASE_RUNBOOK.md](../../../docs/V17_RELEASE_RUNBOOK.md)

## Workflow
Show setup commands from owner guide. Have owner run `python app.py init` privately in terminal and save generated synthetic credentials; do not collect or print them in Claude. Then `python app.py run` and open loopback address. No public proxy, tunnel, LAN or live data. For validation run `python tools/coachctl.py verify`.
