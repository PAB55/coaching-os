# Private GitHub source-of-truth handoff (V24)

Use a private repository named `coaching-os` owned by the founder or business. Enable MFA and securely preserve recovery access. Invite named collaborators with the least necessary privileges. Claude Code can operate on an authorized local clone. Do not grant unrestricted GitHub permissions. GitHub is version control, not production hosting for this server application.

## First import

For the empty private `PAB55/coaching-os` repository, the V24 source bundle offers a one-commit import instead of staging each file. See `START_HERE.md` for bundle clone and push commands. Use either the bundle or the ZIP workflow below, not both. Remote access was verified, but the source is not uploaded by this package.

Create an empty private repository at https://github.com/new. Do not initialize a README, license, or gitignore on GitHub; this package already includes project files. Extract the V23 ZIP, including hidden `.claude` and `.github` directories, into a clean folder (not over an existing Git clone). Open a terminal in `coaching-os` and inspect all files. Do not import ZIPs, databases, secrets, actual customer data, screenshots containing customer information, backups or real credentials. The bundled previews use synthetic data. Confirm ownership and licensing before adding a license notice; no licensing assignment is created by these instructions.

```sh
git init -b main
git add .
python tools/repo_audit.py
git diff --cached --stat
git diff --cached --name-only
# Inspect staged text and images locally before committing.
git commit -m "Import Coaching OS V23 local release candidate"
git remote add origin https://github.com/YOUR-ACCOUNT/coaching-os.git
git push -u origin main
```

Replace `YOUR-ACCOUNT` with the actual owner. Use GitHub's normal authentication; never paste tokens into Claude or commit them. Do not overwrite an existing repository or force-push. If a repo already has history, clone it, inspect changes, then import in a branch instead.

The audit reads staged blobs, flags disallowed file types, symlinks, database and archive headers, and a limited set of common credential patterns. It does not verify privacy, licensing, all secret formats, prior history, image contents or all sensitive data. Manually review all files and use dedicated secret scanning where available. Rotate any exposed credential.

## Ongoing development

Use feature branches, small commits, and pull requests. Require passing `Local sandbox regression` checks and a human review before merging to main where your GitHub plan supports the rule. The workflow uses read-only repository access, no persisted checkout credentials, no production/provider secrets, and isolated synthetic fixtures. It runs the staged-source audit, all regression tests, companion contracts and actual loopback smoke. It has not been executed on GitHub Actions yet. Run `python tools/coachctl.py verify` locally before each PR; do not assume a CI run passed without inspecting the result. No auto-deployment or production unlock is configured.

```sh
git switch main
git pull --ff-only
git switch -c feature/next-improvement
# Implement changes with Claude Code in this directory.
python tools/coachctl.py verify
git add .
python tools/repo_audit.py
git diff --cached --stat
git commit -m "Describe the verified improvement"
git push -u origin feature/next-improvement
```

Open a PR and review exact changes and CI evidence. Keep `CLAUDE.md`, `.claude/skills/`, verification notes, migrations and tests with source. No real client records or production secrets should enter GitHub or Claude context. Use a separately reviewed production database, secret store, provider accounts, security and legal release process. No public repository or live deployment was created by this handoff.
