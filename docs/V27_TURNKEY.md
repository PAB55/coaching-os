# V27 — one-prompt owner setup

Open the extracted project directory in Claude Code, not just a normal Claude chat. Paste `TURNKEY_PROMPT.md`. The setup is for a **private synthetic product**, not a public launch. No paid provider or account connection is required to explore it.

## One-time setup

Use Python 3.13 (on Windows `py -3.13` may be the correct launcher, on macOS/Linux `python3.13`). From the project directory after approving dependency downloads:

```sh
python tools/turnkey.py setup --install
python tools/turnkey.py status
```

The first command creates a project `.venv` if absent, installs the pinned direct dependencies, verifies versions, runs the isolated regression suite, deterministic companion checks, skills check and actual loopback HTTP journey, then creates or retains a separate synthetic demo. It fails on an unsuccessful verification step rather than claiming readiness. On subsequent runs omit `--install` if dependencies have not changed. `--current-python` is for an already prepared Python 3.13 developer environment; never combines with installation. `--skip-verification` is for a quick demonstration only and its report explicitly says verification was not run. It is not the recommended owner setup.

The private `.coaching-turnkey` directory is excluded from source control and must never be included in a support attachment or project import. It contains `owner.sqlite3`, `setup-status.json` and the first-run `demo-credentials.json`. Open the credentials file yourself in a private local editor; do not ask Claude to read it. Sign in as `owner@example.test` or `client@example.test`. The generated initial passwords are not printed in the setup output. Store them in your password manager and remove the initial credentials file after saving them. Setup will not reset existing accounts or regenerate missing credentials. If credentials were lost, use the documented recovery procedure or a separate fresh synthetic copy; do not destroy existing data. On POSIX the tool checks private ownership and denies group/other file access. Windows inherits the local account's directory ACLs; use a private, nonshared user folder and confirm its permissions manually. Do not run in shared/cloud-synced folders. No operating system keychain integration is provided.

## Start and stop

```sh
python tools/turnkey.py serve
```

Keep the terminal open, then visit http://127.0.0.1:8000. `--port 8001` is available if 8000 is occupied. Stop with Ctrl+C in that terminal; do not forcibly kill just the parent process. The private workspace is retained. A directory lock prevents a second setup/serve command while the first holds it. If a crash leaves `runtime.lock`, first verify no setup or child server is still running; remove only the empty stale lock directory after inspection. Do not remove the database. This owner launcher does not run the staging worker; use V26 private staging for unattended synthetic automation. The old `coachctl.py demo` and `app.py run` are separate developer demos and can print generated passwords, so they are not the default owner path.

`status` reports local setup results and whether the text-source fingerprint matches. It does not contain actual passwords, does not check a running process, does not authenticate the report as third-party evidence, and never grants commercial authorization. The fingerprint covers recognized source and documentation files (not binary previews, the dependency environment or user data). A skipped or failed run is not a passing verification. Do not change files while setup is running. Initial dependency installation can fail before a receipt exists; review that command's actual exit status. The source is tested with an existing pinned Python environment here; fresh package downloads, macOS/Windows and Claude runtime discovery have not been independently tested.

## Launch boundary

The owner setup strips inherited provider flags, keys, external DB path and production mode from its child processes. It does not deploy, provision cloud resources, connect real provider accounts, or accept real clients. Actual provider test transactions, public runtime/managed database and identity, legal review, insurance and independent AI/security review remain outstanding. See `RELEASE_ACCEPTANCE.md` and `V26_PRIVATE_STAGING.md`. The prompt is not authorization to spend money, upload to GitHub or use credentials. See `GITHUB_HANDOFF.md` before any approved import.
