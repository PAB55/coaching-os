# Coaching OS — owner guide for Claude Code

This is an existing local web application, not a Claude artifact or hosted SaaS. Claude Code can inspect, test, modify and guide operation of it. Project-local skills are in `.claude/skills/<name>/SKILL.md`. A normal Claude chat or Claude subscription does not host the public app or supply a client-facing API. No Claude login or key is bundled.

## Start here

Open the extracted folder in Claude Code and paste [`TURNKEY_PROMPT.md`](../TURNKEY_PROMPT.md). Use normal permissions, never unrestricted execution. Follow [`START_HERE.md`](../START_HERE.md) and [`V27_TURNKEY.md`](V27_TURNKEY.md). After authorized dependency installation, `python tools/turnkey.py setup --install` performs local verification and creates the private synthetic owner workspace. `python tools/turnkey.py status` shows the nonsecret setup report; `python tools/turnkey.py serve` starts the loopback app. Read the first-run credential file yourself, not via Claude. `/verify-product` remains available for future isolated regression runs. See `RELEASE_ACCEPTANCE.md` for commercial gates.

## Skills

| Command | Use |
|---|---|
| `/local-demo` | Setup and demonstration |
| `/product-build` | Implement actual outstanding work |
| `/verify-product` | Regression, companion and HTTP checks |
| `/companion-quality` | Improve conversational quality |
| `/client-onboarding` | Test mandatory human intake |
| `/growth-studio` | Acquisition and follow-up experiments |
| `/weekly-business-review` | Aggregate metrics and priorities |
| `/learning-studio` | Create candidate educational programs |
| `/privacy-security` | Audit code and synthetic access tests |
| `/provider-validation` | Authorized synthetic provider checks |
| `/release-readiness` | Review launch evidence |
| `/backup-recovery` | Guide encrypted recovery drill |

All twelve require explicit invocation. Skills are workflow instructions, not independent agents or enforceable security controls. Claude Code runtime discovery has not been tested here. Check skill discovery on the owner's machine using the slash command menu. No MCP servers, unrestricted permissions, or provider secrets are bundled. Do not include real client data in Claude's project context. Official format: https://code.claude.com/docs/en/skills .

## Product boundaries

The owner uses the web app for CRM, appointments, intake, learning, billing and analytics. Clients use the web portal, not her Claude account. They must complete the attended session, approved and confirmed profile, consent and eligible membership. No actual live AI, payments, email, real clients or public hosting are enabled by this guide. The founder is unlicensed; obtain qualified legal review and insurance, independent AI and cybersecurity validation, and production infrastructure before launch. Skills do not override those gates.

## Private GitHub workflow
Use [GITHUB_HANDOFF.md](GITHUB_HANDOFF.md) for the initial source import and feature branch workflow. Keep the complete `.claude` directory in the repository. The app remains local-only.
