# IntegrateX

### An animated data factory for evidence-backed API automation

[![Live Demo](https://img.shields.io/badge/LIVE_DEMO-ENTER_INTEGRATEX-9d7bff?style=for-the-badge)](https://aahanaahir22.github.io/integratex/)
[![IntegrateX CI](https://github.com/aahanaahir22/integratex/actions/workflows/ci.yml/badge.svg)](https://github.com/aahanaahir22/integratex/actions/workflows/ci.yml)
[![Pages](https://github.com/aahanaahir22/integratex/actions/workflows/pages.yml/badge.svg)](https://github.com/aahanaahir22/integratex/actions/workflows/pages.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-76e6c5.svg)](LICENSE)

[Public simulation](https://aahanaahir22.github.io/integratex/) · [Run the managed runtime](docs/MANAGED_RUNTIME.md) · [Scaling experiment](docs/SCALING.md) · [Case study](docs/CASE_STUDY.md) · [Benchmarks](docs/BENCHMARKS.md) · [Verification receipt](docs/VERIFY_WORKFLOW.md) · [90-second recruiter walkthrough](docs/RECRUITER_DEMO.md)

IntegrateX demonstrates how to handle a payment integration when webhooks repeat, a provider returns a rate limit, or a worker is interrupted. The animated Data Factory explains the steps. The authenticated runtime executes one Stripe test workflow and shows what actually happened.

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

## Run and verify

The [managed runtime guide](docs/MANAGED_RUNTIME.md) covers Docker Compose, a native local setup, environment variables, and a disposable restore check. Run the public simulator independently with `npm ci && npm run dev` from `frontend/`.

The release was verified locally with PostgreSQL, Redis, and Celery. Stripe events were signed fixtures. HubSpot and Slack were controlled stubs. The [AWS infrastructure outline](infra/AWS.md) is a deployment target. Staging identity, TLS, managed infrastructure, and provider sandbox smoke tests are tracked in the runtime guide.

## License

MIT © 2026 Aahana Ahir
