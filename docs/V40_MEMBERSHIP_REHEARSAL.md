# V40 — PostgreSQL membership rehearsal coverage

Extends the disposable PostgreSQL rehearsal with shared membership checkout concurrency, generation fencing, invoice rollback, invoice-backed entitlement and cancellation fencing. Uses synthetic fixtures and no provider calls. The existing production lock is unchanged.

Verification status: source review only; this new rehearsal has not been executed. GitHub Actions run 49693944541 reported startup_failure and zero jobs. No root cause is established. A successful disposable PostgreSQL run and full regression remain mandatory before merge/release. This increment does not migrate the application runtime.
