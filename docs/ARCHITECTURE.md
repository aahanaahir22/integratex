# IntegrateX architecture

A Stripe test payment creates one PostgreSQL order. A reviewer decides whether to update a designated HubSpot contact. After a successful CRM update, the worker sends a Slack test notification. The authenticated receipt shows what happened and what still needs an operator.

```mermaid
flowchart TD
    Stripe["Signed Stripe sandbox event"] --> Intake["FastAPI webhook"]
    Intake --> Database[("PostgreSQL delivery, run and outbox")]
    Database --> Dispatcher["Outbox dispatcher"]
    Dispatcher --> Redis["Redis broker"]
    Redis --> Worker["Celery worker"]
    Worker --> Database
    Console["Authenticated approval and receipt"] --> Intake
    Worker --> CRM["HubSpot readback and approved update"]
    CRM --> Slack["Slack test notification"]
```

## Where the guarantees come from

| Decision | Runtime behavior |
|---|---|
| Commit the Stripe delivery and outbox together | Acknowledgment follows the database commit. If Redis is unavailable, the dispatcher can find the committed work in PostgreSQL and publish it after recovery. |
| Deduplicate by delivery and by payment | The delivery ID handles repeated Stripe events. The tenant and payment uniqueness constraint converges distinct Stripe event IDs for the same payment. The order is linked to its original run. |
| Approve one stored CRM proposal | The decision is serialized against the waiting run. The connector checks the proposed field's previous value before applying the change. A stale proposal requires review. Rejection preserves the order and skips both connectors. |
| Check uncertain writes before repeating work | The attempt is written to PostgreSQL before the provider call. An interrupted HubSpot attempt can be confirmed by readback. A result that cannot be confirmed moves the run to review. Slack writes with uncertain outcomes also require review. |
| Separate transient errors from terminal outcomes | The worker schedules bounded retries. An operator can replay an eligible failure from the failed step. The receipt retains attempt and decision history. |

## States an operator sees

| Stage | Observable behavior |
|---|---|
| Queued or running | The work is durable in PostgreSQL and is eligible for dispatch or execution. |
| Waiting for approval | The order already exists. CRM and Slack writes wait for a decision. |
| Approved or rejected | The stored approval decision allows execution or ends the run before downstream writes. |
| Completed, failed, or review required | The receipt shows completed effects, the failed step eligible for replay, or the uncertain outcome that needs a person. |

The public tour simulates these choices in the browser. The managed compiler creates typed plans for a bounded set of operations. The Stripe event uses its pinned flagship plan, while other compiled plans are previews.

[Managed runtime and API](MANAGED_RUNTIME.md) · [Implementation case study](CASE_STUDY.md) · [Scaling and backlog data](SCALING.md) · [Sandbox receipt](STAGING_VERIFICATION.md#mac-staging-provider-receipt)
