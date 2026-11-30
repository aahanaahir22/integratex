"""Record a redacted end-to-end receipt for the IntegrateX runtime."""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime
from uuid import uuid4

import httpx
from sqlalchemy import func, select

from app.database import SessionLocal
from app.runtime_config import settings
from app.runtime_connectors import ConnectorFailure, request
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


def read_provider(label: str, url: str, credential: str, *, params: dict) -> dict:
    for attempt in range(3):
        try:
            return request("GET", url, credential, params=params)
        except ConnectorFailure as exc:
            if exc.kind != "retry" or exc.retry_after > 5 or attempt == 2:
                detail = f" ({exc.transport})" if exc.transport else ""
                raise RuntimeError(f"{label} read failed: {exc.reason}{detail}") from None
            time.sleep(max(1 + attempt, exc.retry_after))


def read_test_contact_property():
    cfg = settings()
    contact = read_provider("HubSpot test property",
                            f"https://api.hubapi.com/crm/v3/objects/contacts/{cfg.hubspot_test_contact}",
                            cfg.hubspot_token, params={"properties": cfg.hubspot_payment_property})
    properties = contact.get("properties", {})
    require(cfg.hubspot_payment_property in properties,
            "HubSpot did not return the configured test property")
    return properties[cfg.hubspot_payment_property]


def read_test_channel_history(**query) -> dict:
    cfg = settings()
    history = read_provider("Slack channel history", "https://slack.com/api/conversations.history", cfg.slack_token,
                            params={"channel": cfg.slack_test_channel, **query})
    errors = {
        "missing_scope": "Slack bot needs the history scope for the test channel",
        "not_in_channel": "Invite the Slack bot to the private test channel",
        "channel_not_found": "Check the Slack test channel ID and bot membership",
        "invalid_auth": "Check the configured Slack bot token",
    }
    require(history.get("ok") is True,
            errors.get(history.get("error"), "The bot could not read the Slack test channel history"))
    return history


def provider_preflight() -> dict:
    cfg = settings()
    require(cfg.connector_mode == "provider" and cfg.mode in {"local", "staging"},
            "Configure provider mode before checking the test resources")
    cfg.check()
    read_test_contact_property()
    read_test_channel_history(limit=1)
    return {"status": "passed", "hubspot": "test property readable", "slack": "test channel history readable"}


def verify_provider_effects(result: dict, *, before_approval: bool) -> None:
    cfg = settings()
    change = result["approval"]["change"]
    require(change["recordId"] == cfg.hubspot_test_contact and change["field"] == cfg.hubspot_payment_property,
            "The approval did not match the configured HubSpot test contact and property")
    expected_value = change["before"] if before_approval else change["after"]
    require(read_test_contact_property() == expected_value,
            "HubSpot did not return the expected test property value")
    started = datetime.fromisoformat(result["createdAt"]).timestamp()
    notification = f"IntegrateX test order recorded. Run {result['id']}."
    history = read_test_channel_history(oldest=f"{started:.3f}", limit=15)
    matches = [message for message in history.get("messages", []) if message.get("text") == notification]
    more = history.get("has_more") or history.get("response_metadata", {}).get("next_cursor")
    expected_count = 0 if before_approval else 1
    require(not more, "Slack history exceeded one page. Use a quiet test channel.")
    require(len(matches) == expected_count, f"Expected {expected_count} matching Slack notifications")


def verify(run_id: str | None, port: int, *, before_approval: bool = False, access_token: str = "") -> dict:
    cfg = settings()
    mode = "provider" if run_id else "stub"
    require(cfg.connector_mode == mode and (cfg.mode == "local" or (run_id and cfg.mode == "staging")),
            f"Configure the runtime for the {mode} verification path")
    require(not before_approval or run_id, "Before-approval read-back requires a provider run")
    if run_id:
        require(re.fullmatch(r"run_[0-9a-f]{32}", run_id) is not None, "Invalid IntegrateX run ID")
    if cfg.mode == "staging":
        require(bool(access_token), "Supply a staging access token on standard input")
    headers = {"Authorization": "Bearer " + (access_token if cfg.mode == "staging" else token())}
    state = "waiting_approval" if before_approval else "completed"
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10, trust_env=False) as client:
        await_readiness(client)
        target = run_id or submit_fixture(client, headers)
        require(client.get(f"{BASE}/runs/{target}").status_code == 401,
                "An unauthenticated caller could read the receipt")
        require(client.post(f"{BASE}/runs/{target}/decision/approved").status_code == 401,
                "An unauthenticated caller could approve a run")
        result = receipt(client, target, state, headers)
    expected_decision = "pending" if before_approval else "approved"
    require(result["connectorMode"] == mode and result["approval"]["status"] == expected_decision,
            "The recorded connector mode or approval was unexpected")
    events = result["events"]
    decisions = [i for i, event in enumerate(events) if event["kind"] == "approval_decided"]
    applied = [i for i, event in enumerate(events) if event["kind"] == "step_succeeded"
               and event.get("step") in {"crm", "slack"}]
    connector_attempts = {step: sum(attempt["step"] == step for attempt in result["attempts"])
                          for step in ("crm", "slack")}
    if before_approval:
        require(not decisions and not applied and not any(connector_attempts.values()),
                "A connector write was attempted before approval")
    else:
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
        verify_provider_effects(result, before_approval=before_approval)
    return {
        "status": "passed",
        "runtimeMode": cfg.mode,
        "connectorMode": mode,
        "webhook": "signed fixture" if mode == "stub" else "provider-mode run supplied by operator",
        "orders": count,
        "authorizationRequired": True,
        "workflowState": state,
        "approval": expected_decision,
        "createdAt": result["createdAt"],
        "approvedAt": result["approval"]["decidedAt"],
        "finishedAt": result["finishedAt"],
        "connectorAttempts": connector_attempts,
        "approvalPrecededConnectors": None if before_approval else True,
        "duplicateReturnedOriginalRun": True if mode == "stub" else None,
        "effects": {
            "hubspot": ("previous test value confirmed" if before_approval else "confirmed by read-back")
            if mode == "provider" else "stored stub effect",
            "slack": ("no matching message" if before_approval else "confirmed in channel history")
            if mode == "provider" else "stored stub effect",
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--provider-preflight", action="store_true", help="Read the configured test resources without writing")
    mode.add_argument("--provider-run", metavar="RUN_ID", help="Read back the specified test-provider run")
    parser.add_argument("--before-approval", action="store_true", help="Verify the pending run and absence of effects")
    parser.add_argument("--port", type=int, default=8000, help="Port on loopback for the runtime API")
    args = parser.parse_args()
    if args.before_approval and not args.provider_run:
        parser.error("--before-approval requires --provider-run")
    try:
        if args.provider_preflight:
            result = provider_preflight()
        else:
            access_token = sys.stdin.readline().strip() if settings().mode == "staging" and args.provider_run else ""
            result = verify(args.provider_run, args.port, before_approval=args.before_approval, access_token=access_token)
    except ConnectorFailure as exc:
        parser.exit(1, f"Provider request failed: {exc.reason}\n")
    except RuntimeError as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
