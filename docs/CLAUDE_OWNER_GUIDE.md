# Coaching OS — owner guide for Claude Code

This is an existing local web application, not a Claude artifact or hosted SaaS. Claude Code can inspect, test, modify and guide operation of it. Project-local skills are in `.claude/skills/<name>/SKILL.md`. A normal Claude chat or Claude subscription does not host the public app or supply a client-facing API. No Claude login or key is bundled.

## Start here

Open the extracted folder in Claude Code and paste [`TURNKEY_PROMPT.md`](../TURNKEY_PROMPT.md). Use normal permissions, never unrestricted execution. Follow [`START_HERE.md`](../START_HERE.md) and [`V27_TURNKEY.md`](V27_TURNKEY.md). After authorized dependency installation, `python tools/turnkey.py setup --install` performs local verification and creates the private synthetic owner workspace. `python tools/turnkey.py status` shows the nonsecret setup report; `python tools/turnkey.py serve` starts the loopback app. Read the first-run credential file yourself, not via Claude. `/technology` (verification playbook) remains available for future isolated regression runs. See `RELEASE_ACCEPTANCE.md` for commercial gates.

## Three skills — no commands to memorize

| Command | Use |
|---|---|
| `/business` | Marketing, growth, finances and educational programs |
| `/clients` | Booking, onboarding and companion quality |
| `/technology` | Setup, engineering, testing, providers, privacy and recovery |

Ask naturally; Claude can choose the relevant skill. The twelve detailed procedures remain under `docs/claude-playbooks/`, not as separate active skills. Skill routing does not grant authorization: separate explicit permission is still required for external actions, spending, providers and deployment. Static validation is not runtime discovery; test on the owner's Claude Code installation. Never include secrets or real client records in Claude context.

## Product boundaries

The owner uses the web app for CRM, appointments, intake, learning, billing and analytics. Clients use the web portal, not her Claude account. They must complete the attended session, approved and confirmed profile, consent and eligible membership. No actual live AI, payments, email, real clients or public hosting are enabled by this guide. The founder is unlicensed; obtain qualified legal review and insurance, independent AI and cybersecurity validation, and production infrastructure before launch. Skills do not override those gates.

## Private GitHub workflow
Use [GITHUB_HANDOFF.md](GITHUB_HANDOFF.md) for the initial source import and feature branch workflow. Keep the complete `.claude` directory in the repository. The app remains local-only.
