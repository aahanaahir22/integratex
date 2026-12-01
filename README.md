# IntegrateX

### An animated data factory for evidence-backed API automation

[![Live Demo](https://img.shields.io/badge/LIVE_DEMO-ENTER_INTEGRATEX-9d7bff?style=for-the-badge)](https://aahanaahir22.github.io/integratex/)
[![IntegrateX CI](https://github.com/aahanaahir22/integratex/actions/workflows/ci.yml/badge.svg)](https://github.com/aahanaahir22/integratex/actions/workflows/ci.yml)
[![Pages](https://github.com/aahanaahir22/integratex/actions/workflows/pages.yml/badge.svg)](https://github.com/aahanaahir22/integratex/actions/workflows/pages.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-76e6c5.svg)](LICENSE)

[Public simulation](https://aahanaahir22.github.io/integratex/) · [Runtime setup](docs/MANAGED_RUNTIME.md) · [Scaling experiment](docs/SCALING.md) · [Case study](docs/CASE_STUDY.md) · [Mac staging receipt](https://github.com/aahanaahir22/integratex/blob/9760b8b799e1f9e7be28925e1e3ac2a079e65875/docs/STAGING_VERIFICATION.md#mac-staging-provider-receipt) · [90-second walkthrough outline](docs/RECRUITER_DEMO.md)

IntegrateX processes Stripe payment webhooks that may repeat, preserves one order per payment, and asks for approval before updating HubSpot or notifying Slack. The browser demo uses simulated data and requires no login. The authenticated FastAPI runtime persists the order, proposal, decision, and execution history in PostgreSQL.

| Verification | Result |
|---|---|
| Provider sandbox on HTTPS Mac staging | One order survived an application restart. HubSpot returned the approved value, Slack contained one matching message, and Stripe redelivery returned the original run ID. [Redacted receipt](https://github.com/aahanaahir22/integratex/blob/9760b8b799e1f9e7be28925e1e3ac2a079e65875/docs/STAGING_VERIFICATION.md#mac-staging-provider-receipt) |
| Local sustained run with connector stubs | 24,000 signed requests at 40 events/sec for 10 minutes with zero HTTP errors, zero scheduled drops, and 222.7 ms acknowledgment p95. [Workload and raw data](docs/SCALING.md) |
| Local concurrent replay with connector stubs | 1,000 deliveries for 100 payments produced exactly 100 orders and 100 workflows. [Resilience run](docs/SCALING.md#reliability-rerun) |

## Flagship workflow

~~~mermaid
flowchart TD
    Stripe["Stripe sandbox"] --> API["FastAPI intake"]
    API --> DB["PostgreSQL and outbox"]
    DB --> Worker["Dispatcher, Redis, and Celery"]
    Worker --> Approve["Operator approval"]
    Approve -->|Approved| Effects["HubSpot and Slack"]
    Approve -->|Rejected| Receipt["Execution receipt"]
    Effects --> Receipt
~~~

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
| Outbox age, retries, acknowledgment latency, and end-to-end trace | [Runtime observability](docs/MANAGED_RUNTIME.md#observe-the-runtime) |
| Keyboard and mobile checks, authenticated browser walkthrough | [Browser tests](frontend/tests/workflow.spec.ts) |
| Reproducible HTTP benchmarks and results | [Benchmark program](backend/scripts/benchmark.py) · [Results](docs/BENCHMARKS.md) |

## Run and verify

The [managed runtime guide](docs/MANAGED_RUNTIME.md) covers Docker Compose, a native local setup, environment variables, and a disposable restore check. Run the public simulator independently with `npm ci && npm run dev` from `frontend/`.

The benchmark uses one host and controlled connector stubs. The Mac staging result covers an application-service restart and sandbox providers. Live Stripe payments and continuous production availability are outside the verified scope. [Deployment runbook](docs/STAGING.md) · [Design decisions](docs/CASE_STUDY.md)

## License

MIT © 2026 Aahana Ahir
