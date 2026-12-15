# V26 — private staging deployment

This is a **private, synthetic demonstration service**, not a public SaaS deployment. The existing application and mandatory session, questionnaire, consent, membership and emergency-pause controls are unchanged. No actual clients, health information, external AI calls, email deliveries or Stripe transactions are allowed in this runtime. The founder is not licensed as a psychologist; the commercial launch gates still apply.

## Native Linux deployment (one process, one database)

Use a dedicated non-root account on a trusted Linux computer or private VM. Install Python 3.13 and dependencies in a virtual environment. The directory must be owned by the service account, mode 0700, and on a local persistent filesystem (not a shared or network filesystem). Do not reuse a real or existing owner-demo database. Clear all provider configuration from the terminal, including even disabled provider flags.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
mkdir -m 700 "$HOME/coaching-staging"
python staging.py init --directory "$HOME/coaching-staging"
python staging.py serve --directory "$HOME/coaching-staging"
```

Open `http://127.0.0.1:8000` on that computer. From a second terminal using the same service account/environment, `python staging.py check --directory "$HOME/coaching-staging"` verifies the HTTP response and recent local worker heartbeat. The initial synthetic login credentials are written to `$HOME/coaching-staging/demo-credentials.json` with mode 0600, never printed by the runtime. Read them privately, and remove the file when no longer needed. Do not paste credentials into chat or Git. A repeat initialization is refused; data persists across clean stop/start. If initialization is interrupted, inspect the private directory and use a new empty directory rather than overriding the old one. Back up first before changing code. Stop the service with Ctrl+C; restart with the same `serve` command and directory.

For a remote trusted Linux VM, only use an authorized SSH tunnel from your own computer (replace the example login with the VM's actual login):

```sh
ssh -N -L 127.0.0.1:8000:127.0.0.1:8000 user@your-private-vm
```

Do not open port 8000 in a firewall or expose it through a reverse proxy, public tunnel or shared host. The application binds loopback only; the existing peer and Host checks remain active. Other local OS users or software on that VM may be able to reach loopback, so use a dedicated trusted VM. The tunnel is for the owner/developer's synthetic testing only, not real customers. No public domain, public HTTPS ingress or hosted production identity has been implemented.

## Optional container deployment (Linux Docker Engine)

Docker/Compose configuration is provided but **not executed in the authoring environment**. Use Docker Engine on a dedicated Linux host; the Compose file intentionally uses host networking to preserve the application's loopback-only peer checks. Host networking is not network isolation. Do not enable an external reverse proxy or publish a port. Review the official Docker host network documentation: https://docs.docker.com/engine/network/drivers/host/.

From the repository root, after reviewing the source:

```sh
docker compose -f deploy/compose.yaml build
docker compose -f deploy/compose.yaml run --rm --no-deps staging init --directory /var/lib/coaching
docker compose -f deploy/compose.yaml up -d --wait
docker compose -f deploy/compose.yaml exec staging python staging.py check --directory /var/lib/coaching
```

Read credentials privately on the trusted host, e.g. `docker compose -f deploy/compose.yaml exec staging cat /var/lib/coaching/demo-credentials.json`. Do not capture this command in shared terminal logs. The named volume persists across container replacement. The image runs as UID/GID 10001, with a read-only root filesystem, dropped capabilities, no-new-privileges, and a separate writable data volume. If volume ownership or permissions do not meet the startup checks, stop and inspect with an administrator; do not loosen the runtime checks or mount a host home directory. No live provider environment or credentials are passed to the container. `docker compose -f deploy/compose.yaml down` stops the service; **do not add `-v`** unless intentionally destroying the synthetic volume after backup. The GitHub container workflow is configured to validate a fresh disposable volume only, never an owner volume. A healthy status is not a commercial readiness verdict.

## Runtime and recovery

One Linux process owns an exclusive file lock for the staging directory. It validates the seeded synthetic database before startup, performs existing additive initialization, executes a local background tick at startup and every 60 seconds, and fails the service if a periodic tick raises an exception. The worker only runs local simulated jobs and prunes expired AI state; it does not invoke Stripe reconciliation or external email. Existing application-level SQLite transactions serialize writes. Health requires both a successful HTTP check and a recent worker heartbeat; the service intentionally has no automatic production unlock or network provider path. The Compose restart policy restarts an exited process, not merely an unhealthy one. Investigate persistent failures; do not rely on automatic restart as an alert system.

Use the existing encrypted backup CLI against the staging database after stopping the service. Example, with a private backup directory already created:

```sh
COACH_DB="$HOME/coaching-staging/staging.sqlite3" python app.py backup --file "$HOME/private-backups/staging.cos"
COACH_DB="$HOME/coaching-staging/staging.sqlite3" python app.py verify-backup --file "$HOME/private-backups/staging.cos"
```

Keep a unique passphrase outside source control; test restoration to a separate new path as described in the recovery documentation. A restored database revokes sessions and disables providers. Do not overwrite the running database. Use a separate recovery directory and the normal sandbox recovery guide; do not assume a recovery copy can be swapped into a running staging service.

## Commercial deployment still required

This is a deployable staging foundation, not the public launch architecture. The next engineering milestone is a separately reviewed production database/identity migration (the current source uses SQLite-specific SQL, migrations and transaction semantics), with an isolated worker, HTTPS origin/cookie policy, verified external billing webhooks, secret management, retention and recovery, monitoring and abuse controls. That migration must include concurrency and data-integrity tests against the actual target database, not merely changing a connection string. Actual authorized provider testing, independent security and AI safety review, legal scope approval and insurance are still required. No server account, DNS, cloud billing, real credentials or approval was supplied. See RELEASE_ACCEPTANCE.md.
