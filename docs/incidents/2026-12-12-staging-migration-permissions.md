# Staging migration blocked by container file permissions

**Date:** December 12, 2026

**Environment:** Disposable IntegrateX Docker Compose benchmark stack on macOS, using PostgreSQL, Redis, and connector stubs.

**Impact:** The migration job failed, so Compose could not start the API, dispatcher, or Celery worker. The hosted benchmark was delayed. The affected scope was the isolated benchmark stack.

## Timeline and evidence

| Step | Observation |
| --- | --- |
| Detect | Images built and PostgreSQL and Redis reported healthy. The one-shot migration exited 255 with `No 'script_location' key found in configuration`. Compose held the dependent services. |
| Isolate | Explicitly supplying the repository's `alembic.ini` let Alembic load its configuration. It then exited 1 with `PermissionError: [Errno 13] Permission denied: '/app/migrations/env.py'`. |
| Fix | Rebuilt the benchmark images with the copied application source, migration files, scripts, and configuration owned by the non-root `integratex` user. |
| Verify startup | The migration exited 0. Compose started the API, dispatcher, and worker. The private readiness endpoint returned HTTP 200. |
| Verify intake | On the rebuilt stack, the HTTPS smoke test accepted and completed five signed fixtures. Reconciliation found five unique orders, zero missing or duplicate orders, and an empty outbox. |

## Root cause

The benchmark checkout was created under `umask 077`. The Dockerfile was using plain `COPY` for runtime files, which preserved the restrictive source permissions and made root their owner in the image. The default runtime user was `integratex` (UID 10001). Supplying the Alembic configuration explicitly revealed that this user could not read the migration entry point. Changing the image ownership addressed the failing permission boundary while retaining the non-root runtime user.

## Regression coverage

The existing [staging smoke job](../../.github/workflows/workflow-receipt.yml) invokes [the disposable staging fixture](../../infra/staging/smoke-fixture.sh). It now builds from owner-only backend source permissions, starts with a fresh Compose database, checks that migrations complete, and verifies that UID 10001 can read both the Alembic configuration and the migration entry point. The fixture then exercises readiness and signed HTTPS intake.
