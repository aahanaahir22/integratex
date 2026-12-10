# Review IntegrateX

| Time | Open | What to look for |
|---|---|---|
| 0–1 min | [Public factory](https://aahanaahir22.github.io/integratex/) | Start a payment, approve the CRM proposal, simulate a rate limit and resend the payment. The simulated receipt shows one order and both outcomes. |
| 1–2 min | [Mac sandbox receipt](STAGING_VERIFICATION.md#mac-staging-provider-receipt) | Verify test-mode Stripe delivery, authenticated approval, HubSpot readback, one matching Slack notification, and redelivery. |
| 2–3 min | [Architecture](ARCHITECTURE.md) and [runtime acceptance tests](../backend/tests/test_runtime_http.py) | Follow the transaction, outbox, worker, and approval. Find the tests for broker interruption, racing decisions, and worker loss around a connector write. |
| 3–4 min | [Scaling experiment](SCALING.md) | Compare matched probes at 40 events/sec, look at the approval backlog at 55 events/sec, and distinguish acknowledgment from completion. |
| 4–5 min | [Run it locally](MANAGED_RUNTIME.md#run-locally-with-docker-compose) | Start the stack with test stubs and generate a persisted receipt from a signed local fixture. |

For a short demonstration, use the [90-second walkthrough](RECRUITER_DEMO.md). Discuss what happens if an external write succeeds just before the worker stops, then compare that recovery with payment-level deduplication.
