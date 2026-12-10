# IntegrateX · 90-second engineering walkthrough

[Watch the 90-second captioned walkthrough](review/walkthrough.mp4) · [Captions](review/walkthrough.vtt) · [Redacted local fixture receipt](review/local-fixture-receipt.json)

The video combines browser captures from the public simulation and a signed local PostgreSQL, Redis, and Celery fixture, plus a card summarizing the historical benchmark. The runtime captures show a controlled rate limit, the receipt after retry, and one completed run. The walkthrough transcript below also describes the signed replay and the measurements.

The [public Data Factory](https://aahanaahir22.github.io/integratex/) opens without sign-in. Follow the [managed runtime guide](MANAGED_RUNTIME.md) to show an actual local execution with a signed fixture and controlled connector stubs. Start a disposable test run and sign into the operations console before recording. Keep the access token off screen.

| Time | Show | Say |
|---|---|---|
| 0–10 s | Start the public Data Factory tour. | “IntegrateX processes webhook deliveries that can repeat and writes that can fail at any step.” |
| 10–20 s | Show the outbox and worker path. | “The webhook, run, and outbox row commit in PostgreSQL together. Redis can go offline without losing the accepted event.” |
| 20–36 s | Open the pending Human Guard and inspect the exact CRM proposal. | “The order already exists. The test contact, field and proposed value are stored with the run. The CRM step is paused for approval.” |
| 36–51 s | Schedule a rate limit, approve the change, then open the failure lab and diagnostics. | “The first write receives a controlled rate limit. The console shows the retry reason, the last successful step, and when the run is eligible to continue.” |
| 51–65 s | Show the persisted receipt. Replay the identical signed fixture. | “The first attempt and retry survived in the audit history. The replay returned the original run ID. The database has one order.” |
| 65–78 s | Show the matched 40 events/sec probe. | “The worker reuses claimed records. In the matched probe, HTTP acknowledgment p95 went from 158.0 ms to 138.1 ms and automated completion p95 went from 356.1 ms to 319.2 ms.” |
| 78–90 s | Show the sustained test and benchmark report. | “At 40 events per second for ten minutes, 24,000 workflows completed after drain. Acknowledgment p95 was 222.7 milliseconds. The 55 events/sec probe built up pending approvals. The report includes raw observations, commits, and replay commands.” |

[Case study](CASE_STUDY.md) · [Measured scaling results](SCALING.md) · [Fixture verification](https://github.com/aahanaahir22/integratex/actions/runs/46273600830)

### Interview prompts

1. **Why store an outbox row in PostgreSQL?** The accepted event and the work to dispatch share one transaction. If the broker is unavailable, the dispatcher can retry from the committed outbox row.
2. **What happens if a worker dies after updating the CRM record?** The attempt was committed before the update. A replacement worker checks for the approved value. It can continue when that evidence is present. An unverified write pauses for review.
3. **What limited your benchmark?** At higher offered rates, approval requests waited longer and acknowledgment latency rose. Removing repeated worker reads helped the matched 40 events/sec probe. The 55 events/sec probe still showed a growing approval backlog, which is visible separately from the broker outbox.
