# IntegrateX

A payment workflow that keeps one order per Stripe payment, waits for approval before updating the CRM, and records what happened.

[![Live Demo](https://img.shields.io/badge/LIVE_DEMO-ENTER_INTEGRATEX-9d7bff?style=for-the-badge)](https://aahanaahir22.github.io/integratex/)
[![IntegrateX CI](https://github.com/aahanaahir22/integratex/actions/workflows/ci.yml/badge.svg)](https://github.com/aahanaahir22/integratex/actions/workflows/ci.yml)
[![Pages](https://github.com/aahanaahir22/integratex/actions/workflows/pages.yml/badge.svg)](https://github.com/aahanaahir22/integratex/actions/workflows/pages.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-76e6c5.svg)](LICENSE)

[Public simulation](https://aahanaahir22.github.io/integratex/) · [Run the managed runtime](docs/MANAGED_RUNTIME.md) · [Scaling experiment](docs/SCALING.md) · [Case study](docs/CASE_STUDY.md) · [Benchmarks](docs/BENCHMARKS.md) · [Verification receipt](docs/VERIFY_WORKFLOW.md) · [90-second recruiter walkthrough](docs/RECRUITER_DEMO.md)

Follow one Stripe payment from webhook intake to a PostgreSQL order, an approval, and an execution receipt. The public simulator lets you replay the same payment or give HubSpot a temporary rate limit before you inspect the receipt.

## Flagship workflow

1. FastAPI verifies and normalizes a Stripe test PaymentIntent success event.
2. PostgreSQL records the event and an outbox entry atomically. A dispatcher sends runnable work to Celery through Redis.
3. The worker creates one order per payment and proposes a change to an existing HubSpot contact.
4. A reviewer approves or rejects the exact change. Approval continues the run. Rejection stops the CRM mutation and Slack notification.
5. The execution receipt shows the pinned plan version, order, attempts, approval decision, and audit history.

The runtime's compiler builds typed plans for a bounded set of Stripe, PostgreSQL, HubSpot, and Slack requests, with per-operation documentation. Test connector stubs reproduce retry and timeout behavior. The public GitHub Pages tour works without an account or API key.

## Review the implementation

| Concern | Entry point |
|---|---|
| Verified webhook intake, organization-scoped authorization, receipt | [Runtime API](backend/app/runtime_api.py) |
| Durable dispatch, approval wait, retries, interrupted attempts | [Worker and dispatcher](backend/app/runtime_worker.py) |
| Versioned contracts, dependencies and evidence | [Managed compiler](backend/app/runtime_compiler.py) |
| PostgreSQL state and database-enforced idempotency | [Runtime data models](backend/app/runtime_models.py) |
| Concurrent delivery, broker interruption, approval and trace checks | [HTTP acceptance tests](backend/tests/test_runtime_http.py) |
| Keyboard and mobile checks, authenticated browser walkthrough | [Browser tests](frontend/tests/workflow.spec.ts) |
| Reproducible HTTP benchmarks and results | [Benchmark program](backend/scripts/benchmark.py) · [Results](docs/BENCHMARKS.md) |

## What each environment verifies

| Environment | Evidence |
| --- | --- |
| [Public GitHub Pages tour](https://aahanaahir22.github.io/integratex/) | A simulated payment, approval, retry, and duplicate delivery. No account or provider keys required. |
| [Managed-runtime CI](https://github.com/aahanaahir22/integratex/actions/runs/46868492978) | Signed Stripe fixtures against PostgreSQL, Redis, and Celery, with HubSpot and Slack stubs. Covers duplicate deliveries, racing approval decisions, transient provider failures, broker interruption, and worker loss. |
| [Provider sandbox on a disposable runner](docs/STAGING_VERIFICATION.md#provider-receipt) | One Stripe sandbox payment and redelivery, one order, a HubSpot test-field update, and one Slack notification, with provider readbacks. |

## Run and verify

The [managed runtime guide](docs/MANAGED_RUNTIME.md) covers Docker Compose, a native local setup, environment variables, and a disposable restore check. Run the public simulator independently with `npm ci && npm run dev` from `frontend/`.

The [AWS infrastructure outline](infra/AWS.md) describes a deployment target. Persistent staging verification is tracked in the [staging runbook](docs/STAGING.md).

## License

MIT © 2026 Aahana Ahir
