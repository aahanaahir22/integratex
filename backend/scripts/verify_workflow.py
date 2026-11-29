"""Record a redacted end-to-end receipt for the local IntegrateX runtime."""
from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime
from uuid import uuid4

import httpx
from sqlalchemy import func, select

from app.database import SessionLocal
from app.runtime_config import settings
from app.runtime_connectors import request
from app.runtime_models import Order, StubEffect
from scripts.local_fixture import signed, token

BASE = "/api/runtime"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def await_readiness(client: httpx.Client) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            if client.get("/ready", timeout=2).status_code == 200:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.25)
    raise RuntimeError("The API, PostgreSQL, and worker processes did not become ready")


def receipt(client: httpx.Client, run_id: str, state: str, headers: dict) -> dict:
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        response = client.get(f"{BASE}/runs/{run_id}", headers=headers)
        response.raise_for_status()
        result = response.json()
        if result["status"] == state:
            return result
        if result["status"] in {"failed", "review", "rejected"}:
            raise RuntimeError(f"Workflow ended in {result['status']}")
        time.sleep(0.25)
    raise RuntimeError(f"Timed out waiting for {state}")


def submit_fixture(client: httpx.Client, headers: dict) -> str:
    payment = uuid4().hex
    delivery = signed(payment)
    response = client.post(f"{BASE}/webhooks/stripe", **delivery)
    require(response.status_code == 202, f"Expected a new webhook run, got HTTP {response.status_code}")
    run_id = response.json()["runId"]
    pending = receipt(client, run_id, "waiting_approval", headers)
    require(pending["approval"]["status"] == "pending", "The CRM approval gate did not pause")
    require(pending["order"] is not None, "The order was missing before approval")
    with SessionLocal() as db:
        require(not db.scalars(select(StubEffect.step).where(StubEffect.run_id == run_id)).first(),
                "A connector effect occurred before approval")
    response = client.post(f"{BASE}/runs/{run_id}/decision/approved", headers=headers)
    response.raise_for_status()
    response = client.post(f"{BASE}/webhooks/stripe", **delivery)
    require(response.status_code == 200 and response.json() == {"status": "duplicate", "runId": run_id},
            "The repeated webhook did not return the original run")
    return run_id


def verify_provider_effects(result: dict) -> None:
    cfg = settings()
    change = result["approval"]["change"]
    require(change["recordId"] == cfg.hubspot_test_contact and change["field"] == cfg.hubspot_payment_property,
            "The approval did not match the configured HubSpot test contact and property")
    contact = request("GET", f"https://api.hubapi.com/crm/v3/objects/contacts/{cfg.hubspot_test_contact}",
                      cfg.hubspot_token, params={"properties": cfg.hubspot_payment_property})
    require(contact.get("properties", {}).get(cfg.hubspot_payment_property) == change["after"],
            "HubSpot did not return the approved property value")
    started = datetime.fromisoformat(result["createdAt"]).timestamp()
    notification = f"IntegrateX test order recorded. Run {result['id']}."
    history = request("GET", "https://slack.com/api/conversations.history", cfg.slack_token,
                      params={"channel": cfg.slack_test_channel, "oldest": f"{started:.3f}", "limit": 15})
    require(bool(history.get("ok")), "Slack channel history could not be read with the test token")
    matches = [message for message in history.get("messages", []) if message.get("text") == notification]
    more = history.get("has_more") or history.get("response_metadata", {}).get("next_cursor")
    require(len(matches) == 1 and not more, "Expected one test notification in Slack history")


def verify(run_id: str | None, port: int) -> dict:
    cfg = settings()
    mode = "provider" if run_id else "stub"
    require(cfg.mode == "local" and cfg.connector_mode == mode,
            f"This verifier requires local mode with {mode} connectors")
    if run_id:
        require(re.fullmatch(r"run_[0-9a-f]{32}", run_id) is not None, "Invalid IntegrateX run ID")
    headers = {"Authorization": "Bearer " + token()}
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10, trust_env=False) as client:
        await_readiness(client)
        require(client.get(f"{BASE}/runs").status_code == 401, "An unauthenticated caller could list runs")
        target = run_id or submit_fixture(client, headers)
        result = receipt(client, target, "completed", headers)
    require(result["connectorMode"] == mode and result["approval"]["status"] == "approved",
            "The recorded connector mode or approval was unexpected")
    events = result["events"]
    decisions = [i for i, event in enumerate(events) if event["kind"] == "approval_decided"]
    applied = [i for i, event in enumerate(events) if event["kind"] == "step_succeeded"
               and event.get("step") in {"crm", "slack"}]
    require(len(decisions) == 1 and len(applied) == 2 and decisions[0] < min(applied),
            "The connector steps were not both recorded after approval")
    require({events[i]["step"] for i in applied} == {"crm", "slack"}, "A connector step was missing")
    with SessionLocal() as db:
        count = db.scalar(select(func.count()).select_from(Order).where(Order.run_id == target))
        require(count == 1, "Expected one persisted order")
        if mode == "stub":
            effects = set(db.scalars(select(StubEffect.step).where(StubEffect.run_id == target)))
            require(effects == {"crm", "slack"}, "Expected one stored effect for each stub")
    if mode == "provider":
        verify_provider_effects(result)
    return {
        "status": "passed",
        "connectorMode": mode,
        "webhook": "signed fixture" if mode == "stub" else "provider-mode run supplied by operator",
        "orders": count,
        "authorizationRequired": True,
        "approvalPrecededConnectors": True,
        "duplicateReturnedOriginalRun": True if mode == "stub" else None,
        "effects": {"hubspot": "confirmed by read-back" if mode == "provider" else "stored stub effect",
                    "slack": "confirmed in channel history" if mode == "provider" else "stored stub effect"},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider-run", metavar="RUN_ID", help="Read back an already approved test-provider run")
    parser.add_argument("--port", type=int, default=8000, help="Port on loopback for the local API")
    args = parser.parse_args()
    print(json.dumps(verify(args.provider_run, args.port), indent=2))


if __name__ == "__main__":
    main()
