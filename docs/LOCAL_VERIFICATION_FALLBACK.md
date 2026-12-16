# Local verification fallback (synthetic only)

GitHub Actions startup failure is not a test failure or a pass. Until runner access is restored, use a clean checkout of the exact candidate commit, Python 3.13, Node.js 22 or newer and the pinned requirements. Record the commit SHA and actual command exit codes; do not attach credentials, databases, or client data to PRs. A local pass is not a GitHub check-run result.

```sh
git rev-parse HEAD
git status --porcelain
python tools/repo_audit.py
python -m pip install -r requirements.txt
python tools/coachctl.py components
python tools/coachctl.py quick
python tools/coachctl.py verify
python tools/postgres_rehearsal.py inventory
```

The component suite is a fixed Python unit/contract subset plus the Node voice tests; it refuses incomplete source checkouts and is not a full regression. The quick suite covers versioned V22+ and release-prefixed Python tests plus voice tests, deterministic companion checks and schema drift. Verify runs the complete Python suite, voice tests, deterministic companion checks, schema drift check and loopback smoke journey. Both fail if Node 22+ is unavailable. The same verify command runs in CI, without duplicating the voice suite. Both remain sandbox-only. For optional browser testing, use the existing release acceptance guide.

## Actual PostgreSQL 16 execution when Actions cannot start

Run only in an isolated development environment with a local Docker daemon and no real customer data. This Bash example starts a new disposable fixture container with a random loopback-only port, no mounts of owner data, and fixed nonsecret fixture credentials. It may download the PostgreSQL image. It never targets an existing database. Run in a prepared isolated Python environment, not system Python.

```bash
(
set -euo pipefail
python -m pip install 'psycopg[binary]==3.2.9'
cid="$(docker run --rm -d -p 127.0.0.1::5432 \
  -e POSTGRES_USER=fixture -e POSTGRES_PASSWORD=disposable-fixture-only \
  -e POSTGRES_DB=coaching_fixture postgres:16)"
trap 'docker rm -f "$cid" >/dev/null 2>&1 || true' EXIT
for attempt in {1..60}; do
  if docker exec "$cid" pg_isready -h 127.0.0.1 -U fixture -d coaching_fixture; then
    break
  fi
  sleep 1
done
docker exec "$cid" pg_isready -h 127.0.0.1 -U fixture -d coaching_fixture
docker cp deploy/postgres/schema.sql "$cid":/tmp/schema.sql
docker cp deploy/postgres/rehearsal.sql "$cid":/tmp/rehearsal.sql
docker exec "$cid" psql -X -v ON_ERROR_STOP=1 -U fixture -d coaching_fixture -f /tmp/rehearsal.sql
test "$(docker exec "$cid" psql -X -At -U fixture -d coaching_fixture -c "SELECT count(*) FROM pg_namespace WHERE nspname='coaching_rehearsal'")" = 0
port="$(docker port "$cid" 5432/tcp | awk -F: '/^127\.0\.0\.1:/ {print $NF}')"
test -n "$port"
PGPORT="$port" COACH_POSTGRES_REHEARSAL=disposable-fixture-only python tools/postgres_booking_rehearsal.py
)
```

Check the exit status and verify the disposable container was removed. Do not run against a remote Docker context; check `docker context show` and local daemon configuration first. The schema guard is intentionally explicit: if tables change, review the generated DDL and update the rehearsal assertion together. The offline regression catches count drift but does not prove PostgreSQL compatibility.

Record separate outcomes for full regression, deterministic companion checks, schema drift, actual PostgreSQL schema/transaction rehearsal, browser navigation, and GitHub Actions. No provider tests or production authorization are implied; the production lock and human onboarding remain mandatory.

## Current candidate diagnosis

Run 49827308907 on 86595c454497 returned startup_failure, path BuildFailed and zero jobs. No pytest failure logs exist for that run. The account/runner startup cause cannot be established from that response. Do not disable required checks or claim CI is repaired. The 25 locally available prior fixture tests were rerun successfully; eight new isolated regression tests passed (0.05s), covering verification planning and preservation of overdue/check-in constraints in personalized replies. The four exact tested source/test blobs are checked after commit. A full checkout, real PostgreSQL and successful runner startup are still required.
