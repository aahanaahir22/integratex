# IntegrateX

**Reliable payment-to-CRM orchestration** · Python, FastAPI, PostgreSQL, Redis and Celery.

A Stripe payment enters a durable workflow that creates exactly one order per payment, requires approval before updating HubSpot, and records retries and downstream effects in an inspectable receipt.

[![Live Demo](https://img.shields.io/badge/LIVE_DEMO-ENTER_INTEGRATEX-9d7bff?style=for-the-badge)](https://aahanaahir22.github.io/integratex/)
[![IntegrateX CI](https://github.com/aahanaahir22/integratex/actions/workflows/ci.yml/badge.svg)](https://github.com/aahanaahir22/integratex/actions/workflows/ci.yml)
[![Pages](https://github.com/aahanaahir22/integratex/actions/workflows/pages.yml/badge.svg)](https://github.com/aahanaahir22/integratex/actions/workflows/pages.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-76e6c5.svg)](LICENSE)

[Live demo](https://aahanaahir22.github.io/integratex/) · [90-second walkthrough](docs/RECRUITER_DEMO.md) · [Architecture](docs/ARCHITECTURE.md) · [Benchmark](docs/SCALING.md) · [Raw data](docs/benchmarks/scaling/) · [Mac sandbox receipt](docs/STAGING_VERIFICATION.md#mac-staging-provider-receipt)

Follow one simulated Stripe payment through order creation and a CRM approval. Try a rate limit or resend the payment, then see the result in the receipt. Operators using the managed runtime can inspect the approval, retries, and provider effects for a persisted run.

## Evidence at a glance

| Result | Test context |
|---|---|
| **24,000/24,000 workflows completed** | 600-second local run at 40 signed fixture requests/sec; zero HTTP errors or scheduled drops, completion after drain. [Scaling report](docs/SCALING.md) |
| **10,800 → 1,800 targeted primary-key reads** | Matched 40 events/sec local comparison, including warm-up. [Query evidence](docs/SCALING.md#matched-query-and-cpu-evidence) |
| **100 orders from 1,000 deliveries** | Optimized local reliability rerun, 100 test payments. [Reliability evidence](docs/SCALING.md#reliability-rerun) |
| **Provider sandbox readback** | One Stripe test payment, one order, one HubSpot update and one Slack notification after redelivery. [Sandbox receipt](docs/STAGING_VERIFICATION.md#provider-receipt) |

The throughput findings are single-host measurements using controlled connector stubs, not production traffic. The provider sandbox is a separate integration check.

**Verify archived evidence offline:** run `python backend/scripts/verify_benchmark_evidence.py` from the repository root. It verifies the published compressed archive checksum, reconciles 24,000 measured request/run records and latency percentiles, checks recorded duplicate-delivery, approval and effect totals, and sums the matched SQL counts. No Docker, database, provider credentials or network required. This checks the committed artifacts and is not a fresh runtime benchmark.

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
| [Mac staging provider sandbox](docs/STAGING_VERIFICATION.md#mac-staging-provider-receipt) | Stripe sandbox over HTTPS, authenticated approval, HubSpot and Slack readbacks, redelivery, and persistence across an application restart. |
| [Provider sandbox on a disposable runner](docs/STAGING_VERIFICATION.md#provider-receipt) | One Stripe sandbox payment and redelivery, one order, a HubSpot test-field update, and one Slack notification, with provider readbacks. |

## Run and verify

The [managed runtime guide](docs/MANAGED_RUNTIME.md) covers Docker Compose, a native local setup, environment variables, and a disposable restore check. Run the public simulator independently with `npm ci && npm run dev` from `frontend/`.

The [AWS infrastructure outline](infra/AWS.md) describes a deployment target. The [staging runbook](docs/STAGING.md) covers host startup, recovery, and the remaining live rollout checks.

## License

MIT © 2026 Aahana Ahir
