"""Read-only sandbox preflight. Never authorizes real customers or providers."""
import argparse
import importlib.metadata as metadata
import json
import os
import sqlite3
from pathlib import Path
import operations

ROOT = Path(__file__).resolve().parent


def inspect(database: Path):
    checks = {}
    checks['sandbox_mode'] = os.getenv('APP_ENV', 'sandbox') == 'sandbox'
    checks['external_provider_modes_off'] = not operations.providers_requested()
    versions = {}
    for entry in (ROOT / 'requirements.txt').read_text().splitlines():
        if not entry.strip() or entry.startswith('#'):
            continue
        name, expected = entry.strip().split('==', 1)
        try:
            actual = metadata.version(name)
        except metadata.PackageNotFoundError:
            actual = None
        versions[name] = {'expected': expected, 'installed': actual, 'matches': actual == expected}
    checks['pinned_dependencies'] = all(v['matches'] for v in versions.values())
    checks['database_exists'] = database.is_file()
    checks['database_integrity_and_synthetic_accounts'] = False
    owners = None
    if checks['database_exists']:
        try:
            with sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True, timeout=3) as db:
                db.execute('PRAGMA query_only=ON')
                db.execute('PRAGMA trusted_schema=OFF')
                operations.validate(db)
                count = db.execute("SELECT count(*) FROM users WHERE role='owner'").fetchone()[0]
                mfa = db.execute("SELECT count(*) FROM mfa JOIN users ON users.id=mfa.user_id WHERE role='owner' AND active=1").fetchone()[0]
                owners = {'total': count, 'mfa_enabled': mfa}
                checks['database_integrity_and_synthetic_accounts'] = True
        except (ValueError, sqlite3.Error, OSError):
            pass
    return {'sandbox_preflight_passed': all(checks.values()), 'production_ready': False,
            'checks': checks, 'dependencies': versions, 'owner_mfa': owners,
            'external_validation_required': ['live synthetic AI and Stripe tests', 'independent AI safety and security review', 'legal scope and insurance approval', 'production infrastructure and privacy review']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, default=Path(os.getenv('COACH_DB', ROOT / 'data' / 'sandbox.sqlite3')))
    report = inspect(parser.parse_args().database)
    print(json.dumps(report, indent=2, sort_keys=True))
    raise SystemExit(0 if report['sandbox_preflight_passed'] else 1)
