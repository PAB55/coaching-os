# V30 — Client companion connector rehearsal

Three owner skills remain unchanged. `client-distribution/companion/SKILL.md` is a separate distributable instruction file, not an owner skill. It is not an authorization or billing mechanism.

## What works locally

The private, synthetic SQLite application exposes a read-only JSON-RPC MCP rehearsal at `POST /mcp`, targeting protocol 2025-11-25 compatibility. It supports initialize, initialized notification, ping, tools/list and tools/call. It is stateless and returns JSON (no SSE or remote hosting). The stdio bridge translates newline-delimited local requests to this endpoint. This is not a certified full MCP implementation or a live host integration.

- `get_my_plan`: current goal IDs, catalog task titles, dates and completion states.
- `compare_my_priorities`: compare own unfinished tasks by deadline, time fit or smallest step.
- `get_my_next_step`: practical next, week, progress or obstacle guidance for an owned goal.

The website remains the only place to edit goals and record completion. The connector accepts no free-text client conversations, names, emails, raw questionnaire or third-party account identifiers. It does not call an AI provider. Client-specific structured data is still private and the host may retain it after retrieval. Do not use real client data.

## Local demo setup

1. Use the existing turnkey demo (`python tools/turnkey.py setup`, then `python tools/turnkey.py serve`). Complete synthetic intake, confirm the profile, accept companion terms and activate the simulated membership.
2. In the client dashboard open **Connectors (demo)**. Select the Claude or ChatGPT test label, confirm sharing, password and second factor if configured. Copy the one-hour token privately, not into a chat. The label is a local bookkeeping label, not proof of host identity.
3. Save it in a private local file outside the repository, with owner-only access (`chmod 600` on POSIX; use equivalent ACLs on Windows). Do not put tokens in JSON configuration, shell history, Git, Claude prompts or support tickets. Use the actual running Python environment and absolute paths.
4. For a local Claude Code/desktop stdio-capable MCP test, configure a server named `coaching-os-local` with command `/absolute/path/to/python` and args `["/absolute/path/to/coaching-os/tools/companion_stdio.py", "--token-file", "/private/path/to/token", "--port", "8000"]`. Adjust port to match the local service. This is a candidate local configuration; host discovery has not been tested. Install the client skill separately in a client-only project or supported skill installation UI; never bundle owner operations skills for subscribers.
5. Ask the client AI to use the authorized connector to retrieve the current plan, then compare priorities. Do not paste private details if the connector is unavailable. To stop access, revoke the platform token on the website, close the bridge, and delete the local token file. Reconnect after expiry by issuing a new token.

Token hashes (not plaintext) are persisted. Reissuing rotates the same platform's token. Consent withdrawal, intake reset/revocation, password reset, MFA changes and security session revocation delete tokens. Emergency pause invalidates the service revision, including after resume. Membership and intake eligibility are checked on every call. Restored databases cannot issue or use connector tokens. Local token files must be private. Revocation cannot remove data already copied into the host's conversation or memory.

## Public integration acceptance gates

- Complete managed production database/runtime and HTTPS deployment; preserve the mandatory human onboarding, verified subscription and independent release gate.
- Use a reviewed OAuth authorization server with resource metadata, appropriate discovery, authorization code + PKCE, audience/scope/issuer validation, exact registered redirect URLs, short-lived tokens, revocation and explicit per-host consent. Do not expose this demo bearer endpoint to the internet or reuse its tokens as production OAuth credentials. Review MCP version compatibility against each host at implementation time.
- Implement host-specific configuration and actual ChatGPT plugin / Claude remote connector tests (including account switching, plan availability, retention, expired/revoked entitlement and platform approval). Remote Claude connectors connect from Anthropic cloud, not the subscriber's local machine. Neither host is connected here. The skill alone cannot retrieve paid data.
- Review platform policies, nonclinical service scope, privacy, disclosures and crisis handling with qualified counsel and independent safety reviewers. Tool restrictions do not control all host-generated conversation; host context, memory, and retention are separate. Never advertise legal immunity or guaranteed safety. Billing remains on the independent website, subject to current platform rules.
- Production monitoring, rate limits, threat modeling, security testing, deletion and host privacy review are required. The current local route rejects external peers and browser-origin API calls. It is deliberately not a hosted connector.

Reference documentation (verify current version and eligibility before deployment):
- https://developers.openai.com/plugins/build/auth
- https://help.openai.com/en/articles/12515353-building-with-the-apps-sdk
- https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp
- https://modelcontextprotocol.io/specification/2025-11-25/basic/transports
