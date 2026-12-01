from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest

from app.runtime_connectors import ConnectorFailure, apply_effect, proposal


def test_stale_crm_approval_pauses_without_sending_a_write():
    cfg = SimpleNamespace(hubspot_test_contact="42", hubspot_payment_property="test_payment", hubspot_token="fixture")
    run = SimpleNamespace(connector_mode="provider", payment_id="pi_new")
    reads = iter(["pi_old", "pi_changed", "pi_changed"])

    def provider(method, url, token, **kwargs):
        assert method == "GET", "A stale proposal issued a write"
        assert url.endswith("/contacts/42")
        return {"properties": {"test_payment": next(reads)}}

    with patch("app.runtime_connectors.settings", return_value=cfg), patch("app.runtime_connectors.request", provider):
        change = proposal(run)
        assert change == {"recordId": "42", "field": "test_payment", "before": "pi_old", "after": "pi_new"}
        with pytest.raises(ConnectorFailure) as error:
            apply_effect(run, "crm", change, 1, None)
        assert (error.value.kind, error.value.reason) == ("review", "approved_record_changed")


@pytest.mark.parametrize(("method", "status", "kind", "reason", "retry_after"), [
    ("GET", 429, "retry", "rate_limited", 7),
    ("GET", 503, "retry", "provider_server_error", 0),
    ("PATCH", 503, "uncertain", "provider_server_error", 0),
    ("PATCH", None, "uncertain", "provider_transport_error", 0),
])
def test_hubspot_transport_contract(monkeypatch, method, status, kind, reason, retry_after):
    cfg = SimpleNamespace(hubspot_test_contact="42", hubspot_payment_property="test_payment", hubspot_token="fixture")
    run = SimpleNamespace(connector_mode="provider", payment_id="pi_new")
    change = {"recordId": "42", "field": "test_payment", "before": "pi_old", "after": "pi_new"}
    methods = []

    def transport(request):
        methods.append(request.method)
        assert request.url.host == "api.hubapi.com"
        assert request.url.path == "/crm/v3/objects/contacts/42"
        assert request.headers["Authorization"] == "Bearer fixture"
        if request.method == "GET":
            assert request.url.params["properties"] == "test_payment"
            if method == "PATCH":
                return httpx.Response(200, json={"properties": {"test_payment": "pi_old"}})
        else:
            assert request.content == b'{"properties":{"test_payment":"pi_new"}}'
        if status is None:
            raise httpx.ReadTimeout("response lost", request=request)
        return httpx.Response(status, headers={"Retry-After": "7"} if status == 429 else {})

    def request(*args, **kwargs):
        with httpx.Client(transport=httpx.MockTransport(transport), trust_env=kwargs.pop("trust_env")) as client:
            return client.request(*args, **kwargs)

    monkeypatch.setattr("app.runtime_connectors.settings", lambda: cfg)
    monkeypatch.setattr("app.runtime_connectors.httpx.request", request)
    with pytest.raises(ConnectorFailure) as error:
        if method == "GET":
            proposal(run)
        else:
            apply_effect(run, "crm", change, 1, None)
    assert (error.value.kind, error.value.reason, error.value.retry_after) == (kind, reason, retry_after)
    assert methods == (["GET"] if method == "GET" else ["GET", "GET", "PATCH"])
