from __future__ import annotations

from dataclasses import dataclass

import httpx
from sqlalchemy.dialects.postgresql import insert

from .database import SessionLocal
from .runtime_config import settings
from .runtime_models import Run, StubEffect, now


@dataclass
class ConnectorFailure(Exception):
    kind: str
    reason: str
    retry_after: float = 0
    transport: str = ""


def checked(response: httpx.Response, *, write: bool) -> dict:
    if response.status_code == 429:
        try:
            delay = max(0, float(response.headers.get("Retry-After", "0")))
        except ValueError:
            delay = 0
        if delay > 3600:
            raise ConnectorFailure("permanent", "provider_retry_after_outside_policy")
        raise ConnectorFailure("retry", "rate_limited", delay)
    if response.status_code >= 500:
        raise ConnectorFailure("uncertain" if write else "retry", "provider_server_error")
    if response.is_error:
        raise ConnectorFailure("permanent", f"provider_http_{response.status_code}")
    try:
        return response.json()
    except ValueError:
        raise ConnectorFailure("uncertain" if write else "retry", "invalid_provider_response") from None


def request(method: str, url: str, token: str, **kwargs) -> dict:
    write = method != "GET"
    try:
        response = httpx.request(method, url, headers={"Authorization": f"Bearer {token}"},
                                 timeout=httpx.Timeout(5, connect=3), trust_env=False, **kwargs)
    except httpx.ConnectError as exc:
        raise ConnectorFailure("retry", "provider_connect_error", transport=type(exc).__name__) from None
    except httpx.LocalProtocolError:
        raise ConnectorFailure("permanent", "provider_invalid_request_format") from None
    except httpx.TransportError as exc:
        raise ConnectorFailure("uncertain" if write else "retry", "provider_transport_error",
                               transport=type(exc).__name__) from None
    return checked(response, write=write)


def proposal(run: Run) -> dict:
    cfg = settings()
    contact = cfg.hubspot_test_contact if run.connector_mode == "provider" else "stub-contact"
    field = cfg.hubspot_payment_property if run.connector_mode == "provider" else "integratex_test_payment"
    url = f"https://api.hubapi.com/crm/v3/objects/contacts/{contact}"
    if run.connector_mode == "provider":
        record = request("GET", url, cfg.hubspot_token, params={"properties": field})
        before = record.get("properties", {}).get(field)
    else:
        before = None
    return {"recordId": contact, "field": field, "before": before, "after": run.payment_id}


def effect_exists(run: Run, step: str, change: dict) -> bool:
    if run.connector_mode == "stub":
        with SessionLocal() as session:
            return session.get(StubEffect, (run.id, step)) is not None
    if step == "crm":
        cfg = settings()
        url = f"https://api.hubapi.com/crm/v3/objects/contacts/{change['recordId']}"
        record = request("GET", url, cfg.hubspot_token, params={"properties": change["field"]})
        return record.get("properties", {}).get(change["field"]) == change["after"]
    return False


def apply_effect(run: Run, step: str, change: dict, attempt: int, fault: str | None) -> None:
    cfg = settings()
    if run.connector_mode == "stub":
        if step == "crm" and attempt == 1 and fault == "rate-limit":
            raise ConnectorFailure("retry", "rate_limited", 1)
        if step == "crm" and fault == "rate-limit-persistent" and run.cycle == 0:
            raise ConnectorFailure("retry", "rate_limited", 1)
        if step == "crm" and fault == "permanent":
            raise ConnectorFailure("permanent", "fixture_rejected")
        with SessionLocal.begin() as session:
            session.execute(insert(StubEffect).values(
                run_id=run.id, step=step, applied_at=now(),
            ).on_conflict_do_nothing())
        if step == "crm" and attempt == 1 and fault == "timeout":
            raise ConnectorFailure("uncertain", "fixture_timeout_after_write")
        return
    if step == "crm":
        url = f"https://api.hubapi.com/crm/v3/objects/contacts/{change['recordId']}"
        if effect_exists(run, step, change):
            return
        record = request("GET", url, cfg.hubspot_token, params={"properties": change["field"]})
        if record.get("properties", {}).get(change["field"]) != change["before"]:
            raise ConnectorFailure("review", "approved_record_changed")
        request("PATCH", url, cfg.hubspot_token, json={"properties": {change["field"]: change["after"]}})
        return
    response = request("POST", "https://slack.com/api/chat.postMessage", cfg.slack_token,
                       json={"channel": cfg.slack_test_channel, "text": f"IntegrateX test order recorded. Run {run.id}."})
    if not response.get("ok"):
        if response.get("error") == "ratelimited":
            raise ConnectorFailure("retry", "rate_limited", 1)
        raise ConnectorFailure("permanent", "slack_rejected")
