# Coaching OS — owner guide for Claude Code

This is an existing local web application, not a Claude artifact or hosted SaaS. Claude Code can inspect, test, modify and guide operation of it. Project-local skills are in `.claude/skills/<name>/SKILL.md`. A normal Claude chat or Claude subscription does not host the public app or supply a client-facing API. No Claude login or key is bundled.

## Start here

The short owner guide is now [`START_HERE.md`](../START_HERE.md). Use `python tools/coachctl.py demo` after installing requirements for a separate provider-disabled local demo. See `RELEASE_ACCEPTANCE.md` for the commercial go/no-go requirements.

1. Extract the complete ZIP including hidden `.claude`. Open the extracted `coaching-os` folder in Claude Code (desktop or terminal). With Claude Code installed, run `claude` in that directory. Use ordinary permission prompts; never enable unrestricted execution.
2. In a private terminal, use Python 3.13. Run `python -m venv .venv`, activate it (`source .venv/bin/activate` on macOS/Linux; `.venv\Scripts\Activate.ps1` on Windows PowerShell), and `python -m pip install -r requirements.txt`.
3. Ensure provider flags and credentials are unset and APP_ENV is sandbox. Do not use real customer data. Run `python app.py init` privately; save generated synthetic passwords securely (printed only on first initialization). Never paste them into Claude. Run `python app.py run` and open http://127.0.0.1:8000. Stop with Ctrl+C. Do not delete existing databases to reset credentials; use a separate synthetic path or the recovery runbook.
4. In Claude Code invoke `/verify-product`. Shell equivalent: `python tools/coachctl.py verify`. `quick` runs skill checks, V22 tests and deterministic companion checks; `browser` runs optional browser smoke.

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
