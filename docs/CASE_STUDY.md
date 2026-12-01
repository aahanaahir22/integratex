# IntegrateX · Reliable webhook workflows under load

IntegrateX receives a signed Stripe test payment event, records one order, pauses for approval of an exact CRM change, and tracks the final notification. Real payment flows have duplicate deliveries, broker outages, and workers that can die after a provider accepts a write. Each failure needs its own recovery decision.

```mermaid
flowchart TB
    stripe["Stripe test event"] --> api["FastAPI"]
    api --> pg[("PostgreSQL")]
    pg --> dispatch["Outbox dispatcher"]
    dispatch --> broker["Redis"]
    broker --> worker["Celery worker"]
    worker --> pg
    worker --> hubspot["HubSpot test contact"]
    worker --> slack["Slack test channel"]
```

## Commit the event before dispatch

Webhook intake validates the signature and commits the delivery, run, and outbox entry in one PostgreSQL transaction. The dispatcher publishes eligible outbox rows to Redis. If publishing fails, the row remains eligible. A published row retains a lease so it can be republished after a crash. The worker uses a PostgreSQL advisory lock to serialize executions of the same run.

## Treat each side effect according to the evidence

The tenant and event ID identify a delivery. The tenant and payment ID identify the order, even when Stripe assigns distinct event IDs to deliveries for that payment. PostgreSQL uniqueness enforces both invariants.

Before an external write, the worker commits the attempt. CRM approval carries the exact record, field, previous value, and proposed value. The connector reads the current provider value and pauses if the proposal is stale. An interrupted worker checks whether the proposed value is already present. When the outcome cannot be verified, it moves the run to review. The HubSpot read and patch are separate requests, leaving a provider-side race if another writer changes the value after the read.

## Measure the work across the pipeline

The local baseline saturated between the 40 and 70 events/sec steps. At 70, acknowledgment p95 was **992.5 ms** and the approval queue reached **681**. PostgreSQL statement metrics showed repeated primary-key reads of the worker's claimed run and attempt. The worker now reuses those records across the claim and execution transactions while holding the same advisory lock. At a matched 40 events/sec, acknowledgment p95 went from **158.0 ms to 138.1 ms** and automated completion p95 went from **356.1 ms to 319.2 ms**. The optimized build then acknowledged and completed **24,000** workflows over the 40 events/sec, 10-minute test and drain, with **222.7 ms p95** acknowledgment and no HTTP errors or scheduled drops. The optimized 55 events/sec probe still accumulated **352** pending approvals. The measured limit spans the API, approval loop, and worker on the shared test host.

## What I would test at 100× the measured rate

Start with separate limits for intake, the outbox, workers, and approval traffic. The 55 events/sec probe already showed that the approval backlog can grow while the outbox stays shallow. At a higher target rate, separate the load producer and approval clients from the runtime host, then repeat the stepped test with provider limits represented explicitly.

At higher throughput, batch outbox claims and evaluate partitioning by tenant and payment before changing brokers. Preserve payment ordering where needed and keep PostgreSQL uniqueness as the intake authority. Evaluate a read replica for historical receipts if read traffic warrants it. Approval decisions and outcome reconciliation need current state, so those reads stay on the primary. Kafka or SQS would change dispatch and replay mechanics. Provider idempotency and confirmation of ambiguous writes would still need explicit handling.

## Review the evidence

- [Public interactive tour](https://aahanaahir22.github.io/integratex/) · [90-second walkthrough](RECRUITER_DEMO.md)
- [Load protocol and raw benchmark evidence](SCALING.md) · [Passing fixture verification and redacted receipt](https://github.com/aahanaahir22/integratex/actions/runs/46273600830)
- [Webhook transaction and approvals](../backend/app/runtime_api.py) · [Outbox, locking and recovery](../backend/app/runtime_worker.py) · [Connector checks](../backend/app/runtime_connectors.py)

The public tour is a simulation. Load and fault tests run the real local API, worker, PostgreSQL, and Redis against controlled connector stubs. [Real provider verification](VERIFY_WORKFLOW.md#verify-an-actual-sandbox-event-and-provider-effects) requires dedicated Stripe, HubSpot, and Slack sandbox resources.
