"""Acceptance tests against a disposable PostgreSQL/Redis runtime and Celery worker."""
from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import httpx
import pytest
from prometheus_client.parser import text_string_to_metric_families
from redis import Redis
from sqlalchemy import func, select

from app.database import SessionLocal
from app.runtime_compiler import FLAGSHIP
from app.runtime_config import settings
from app.runtime_models import Approval, Delivery, Order, Outbox, Run, StubEffect
from scripts.local_fixture import signed, token

pytestmark = pytest.mark.skipif(os.getenv("IX_INTEGRATION") != "1", reason="requires an isolated managed runtime")
BASE = "/api/runtime"


@pytest.fixture
def client():
    url = os.getenv("IX_API_URL", "http://127.0.0.1:8000")
    with httpx.Client(base_url=url, timeout=10, trust_env=False) as client:
        yield client


def auth(role="admin", tenant=None):
    return {"Authorization": "Bearer " + token(role, tenant)}


def post(client, name, **kwargs):
    return client.post(f"{BASE}/webhooks/stripe", **signed(name, **kwargs))


def waiting(client, run_id, state="waiting_approval", timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = client.get(f"{BASE}/runs/{run_id}", headers=auth())
        response.raise_for_status()
        receipt = response.json()
        if receipt["status"] == state:
            return receipt
        time.sleep(0.1)
    pytest.fail(f"Run {run_id} stayed {receipt['status']} instead of reaching {state}")


def create(client):
    response = post(client, uuid4().hex)
    assert response.status_code == 202, response.text
    return response.json()["runId"]


def decide(client, run_id, decision, headers=None):
    return client.post(f"{BASE}/runs/{run_id}/decision/{decision}", headers=headers or auth())


def applied(run_id):
    with SessionLocal() as db:
        return set(db.scalars(select(StubEffect.step).where(StubEffect.run_id == run_id)))


def test_invalid_testmode_and_unsupported(client):
    name = uuid4().hex
    body = signed(name)
    body["headers"]["Stripe-Signature"] += "0"
    assert client.post(f"{BASE}/webhooks/stripe", **body).status_code == 400
    assert post(client, name, live=True).status_code == 400
    result = post(client, name, event_type="payment_intent.created")
    assert result.status_code == 200 and result.json()["status"] == "ignored"
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Run).where(Run.payment_id == f"pi_{name}")) == 0
        assert db.get(Delivery, (settings().stripe_tenant, f"evt_{name}")) is None


def test_concurrent_event_and_payment_deduplication(client):
    name = uuid4().hex
    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(lambda i: post(client, name, event=f"evt_{name}_{i % 2}"), range(16)))
    assert [r.status_code for r in outcomes].count(202) == 1
    assert [r.status_code for r in outcomes].count(200) == 15
    run_id, = {r.json()["runId"] for r in outcomes}
    waiting(client, run_id)
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Delivery).where(Delivery.run_id == run_id)) == 2
        assert db.scalar(select(func.count()).select_from(Order).where(Order.run_id == run_id)) == 1
        assert db.scalar(select(func.count()).select_from(Run).where(
            Run.tenant == settings().stripe_tenant, Run.payment_id == f"pi_{name}")) == 1
    assert applied(run_id) == set()


def test_approval_is_persistent_and_racing_decisions_do_not_duplicate(client):
    run_id = create(client)
    before = waiting(client, run_id)
    assert before["order"]["amountMinor"] == 12900
    assert before["approval"]["change"]["field"] == "integratex_test_payment"
    assert applied(run_id) == set()
    assert decide(client, run_id, "approved", auth("operator")).status_code == 403
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: decide(client, run_id, "approved"), range(4)))
    assert all(result.status_code == 200 for result in results)
    assert decide(client, run_id, "rejected").status_code == 409
    after = waiting(client, run_id, "completed")
    assert applied(run_id) == {"crm", "slack"}
    assert [event["kind"] for event in after["events"]].count("approval_decided") == 1
    assert [(a["step"], a["number"], a["status"]) for a in after["attempts"]] == [
        (step, 1, "succeeded") for step in ("order", "propose", "crm", "slack")
    ]


def test_rejection_and_tenant_isolation(client):
    run_id = create(client)
    receipt = waiting(client, run_id)
    other = auth(tenant="unrelated")
    for endpoint in (f"/runs/{run_id}", f"/workflows/{receipt['workflowId']}"):
        assert client.get(BASE + endpoint, headers=other).status_code == 404
    assert decide(client, run_id, "approved", other).status_code == 404
    assert client.get(f"{BASE}/runs", headers=other).json() == []
    with SessionLocal() as db:
        assert db.get(Approval, run_id).status == "pending"
    assert client.get(f"{BASE}/runs", headers={"X-Demo-Role": "admin"}).status_code == 401
    assert decide(client, run_id, "rejected").status_code == 200
    assert decide(client, run_id, "approved").status_code == 409
    waiting(client, run_id, "rejected")
    assert applied(run_id) == set()


def test_late_delivery_preserves_a_rejected_run(client):
    name = uuid4().hex
    assert post(client, name, timestamp=int(time.time()) - 3600).status_code == 400
    intake = post(client, name)
    assert intake.status_code == 202
    run_id = intake.json()["runId"]
    older = post(client, name, event=f"evt_{name}_created", event_type="payment_intent.created")
    assert older.status_code == 200 and older.json() == {"status": "ignored"}
    waiting(client, run_id)
    assert decide(client, run_id, "rejected").status_code == 200
    before = waiting(client, run_id, "rejected")

    late = post(client, name, event=f"evt_{name}_late")
    assert late.status_code == 200
    assert late.json() == {"status": "duplicate", "runId": run_id}
    assert waiting(client, run_id, "rejected") == before
    assert applied(run_id) == set()
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Order).where(Order.run_id == run_id)) == 1
        assert db.scalar(select(func.count()).select_from(Delivery).where(Delivery.run_id == run_id)) == 2


def test_metrics_require_authentication_and_isolate_tenants(client):
    path = f"{BASE}/operations/metrics"
    assert client.get(path).status_code == 401
    run_id = create(client)
    waiting(client, run_id)
    response = client.get(path, headers=auth("auditor"))
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-type"].startswith("text/plain")
    values = {(s.name, tuple(s.labels.items())): s.value
              for family in text_string_to_metric_families(response.text) for s in family.samples}
    assert values["integratex_runs", (("status", "waiting_approval"),)] >= 1
    assert values["integratex_stripe_ack_seconds_count", (("result", "accepted"),)] >= 1
    other = client.get(path, headers=auth("auditor", "unrelated"))
    assert other.status_code == 200
    samples = [s for family in text_string_to_metric_families(other.text) for s in family.samples]
    assert samples and all(s.value == 0 for s in samples)
    assert "integratex_stripe_ack_seconds" not in other.text
    assert run_id not in response.text


@pytest.mark.parametrize(("fault", "state", "expected"), [
    ("rate-limit", "completed", {"crm", "slack"}),
    ("timeout", "completed", {"crm", "slack"}),
    ("permanent", "failed", set()),
])
def test_connector_failures(client, fault, state, expected):
    run_id = create(client)
    waiting(client, run_id)
    assert client.post(f"{BASE}/runs/{run_id}/fault/{fault}", headers=auth()).status_code == 200
    assert decide(client, run_id, "approved").status_code == 200
    result = waiting(client, run_id, state)
    assert applied(run_id) == expected
    kinds = {event["kind"] for event in result["events"]}
    if fault == "rate-limit":
        assert "retry_scheduled" in kinds
        attempts = [row for row in result["attempts"] if row["step"] == "crm"]
        assert len(attempts) == 2 and attempts[0]["status"] == "retry"
        from datetime import datetime
        interval = datetime.fromisoformat(attempts[1]["startedAt"]) - datetime.fromisoformat(attempts[0]["finishedAt"])
        assert interval.total_seconds() >= 0.9
    elif fault == "timeout":
        assert "reconciliation_started" in kinds
        assert len([attempt for attempt in result["attempts"] if attempt["step"] == "crm"]) == 1
    else:
        assert "step_stopped" in kinds
        assert client.post(f"{BASE}/runs/{run_id}/replay", headers=auth()).status_code == 200
        retried = waiting(client, run_id, "failed")
        assert any(event["kind"] == "replay_requested" for event in retried["events"])
        assert len([attempt for attempt in retried["attempts"] if attempt["step"] == "order"]) == 1


def test_retry_exhaustion_and_safe_replay_after_provider_recovers(client):
    run_id = create(client)
    waiting(client, run_id)
    assert client.post(f"{BASE}/runs/{run_id}/fault/rate-limit-persistent", headers=auth()).status_code == 200
    assert decide(client, run_id, "approved").status_code == 200
    halted = waiting(client, run_id, "failed")
    attempts = [a for a in halted["attempts"] if a["step"] == "crm"]
    assert [(a["status"], a["detail"]) for a in attempts] == [
        ("retry", "rate_limited"), ("retry", "rate_limited"), ("failed", "rate_limited"),
    ]
    assert halted["queueDueAt"] is None
    assert applied(run_id) == set()
    assert client.post(f"{BASE}/runs/{run_id}/replay", headers=auth()).status_code == 200
    completed = waiting(client, run_id, "completed")
    assert [(a["step"], a["number"]) for a in completed["attempts"] if a["status"] == "succeeded"] == [
        ("order", 1), ("propose", 1), ("crm", 4), ("slack", 1),
    ]
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Order).where(Order.run_id == run_id)) == 1
    assert applied(run_id) == {"crm", "slack"}


def test_durable_intake_during_broker_interruption(client):
    redis = Redis.from_url(settings().redis_url)
    redis.execute_command("CLIENT", "PAUSE", 2600, "ALL")
    start = time.monotonic()
    run_id = create(client)
    with SessionLocal() as db:
        assert db.get(Outbox, run_id) is not None
    assert time.monotonic() - start < 2
    waiting(client, run_id)
    assert decide(client, run_id, "approved").status_code == 200
    waiting(client, run_id, "completed")


def test_compiler_permissions_and_preview(client):
    endpoint = f"{BASE}/workflows"
    response = client.post(endpoint, headers=auth(), json={"prompt": FLAGSHIP})
    response.raise_for_status()
    assert [op["id"] for op in response.json()["operations"]] == ["verify", "normalize", "order", "propose", "crm", "slack"]
    assert response.json()["operations"][4]["approval"] is True
    payload = {"prompt": "When Stripe payment succeeds, save the order in PostgreSQL."}
    response = client.post(endpoint, headers=auth(), json=payload)
    assert response.json()["executionBinding"] == "preview"
    assert len(response.json()["operations"]) == 3
    assert client.post(endpoint, headers=auth("auditor"), json=payload).status_code == 403


@pytest.mark.skipif(os.getenv("IX_CRASH_WORKER") != "1", reason="requires the crash fixture worker")
@pytest.mark.parametrize(("prefix", "status", "effects"), [
    ("crash_after_", "completed", {"crm", "slack"}),
    ("crash_before_", "review", set()),
])
def test_worker_loss_recovers_or_pauses_an_interrupted_external_write(client, prefix, status, effects):
    response = post(client, prefix + uuid4().hex)
    assert response.status_code == 202
    run_id = response.json()["runId"]
    waiting(client, run_id)
    assert decide(client, run_id, "approved").status_code == 200
    result = waiting(client, run_id, status, timeout=55)
    assert any(event["kind"] == "interrupted_attempt" and event["step"] == "crm" for event in result["events"])
    assert len([attempt for attempt in result["attempts"] if attempt["step"] == "crm"]) == 1
    assert applied(run_id) == effects
    if status == "review":
        assert result["attempts"][-1]["detail"] == "provider_outcome_unverified"
        assert client.post(f"{BASE}/runs/{run_id}/replay", headers=auth()).status_code == 409
