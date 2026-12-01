"""Scrape-time tenant metrics and process-local Stripe intake latency."""
from prometheus_client import CollectorRegistry, Gauge, Histogram, generate_latest


INTAKE_REGISTRY = CollectorRegistry()
STRIPE_ACK = Histogram(
    "integratex_stripe_ack_seconds",
    "Elapsed webhook handler time through durable acceptance or duplicate detection.",
    ("result",),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
    registry=INTAKE_REGISTRY,
)
RUN_STATES = ("queued", "running", "retrying", "waiting_approval", "review", "failed", "rejected", "completed")
for result in ("accepted", "duplicate", "unavailable"):
    STRIPE_ACK.labels(result)


def render_metrics(snapshot: dict, *, include_intake: bool) -> bytes:
    registry = CollectorRegistry()
    for name, help_text, field in (
        ("outbox_depth", "Number of outbox rows for the authenticated tenant.", "queueDepth"),
        ("outbox_oldest_due_seconds", "Age of the oldest due outbox row in seconds.", "oldestDueSeconds"),
        ("recorded_retries", "Persisted retry attempts for the authenticated tenant.", "retries"),
        ("stuck_approvals", "Pending approvals older than ten minutes.", "stuckApprovals"),
    ):
        Gauge(f"integratex_{name}", help_text, registry=registry).set(snapshot[field])

    runs = Gauge("integratex_runs", "Persisted workflow runs by current state.", ("status",), registry=registry)
    for status in RUN_STATES:
        runs.labels(status).set(snapshot["counts"].get(status, 0))
    payload = generate_latest(registry)
    if include_intake:
        payload += generate_latest(INTAKE_REGISTRY)
    return payload
