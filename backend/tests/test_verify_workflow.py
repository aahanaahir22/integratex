from types import SimpleNamespace

import pytest

from scripts import verify_workflow


@pytest.mark.parametrize(("before_approval", "value", "notifications", "passes"), [
    (True, "old", 0, True),
    (True, "new", 0, False),
    (True, "old", 1, False),
    (False, "new", 1, True),
    (False, "old", 1, False),
    (False, "new", 0, False),
    (False, "new", 2, False),
])
def test_provider_receipt_read_back(monkeypatch, before_approval, value, notifications, passes):
    result = {
        "id": "fixture-run",
        "createdAt": "2026-01-01T00:00:00Z",
        "approval": {"change": {"recordId": "test-contact", "field": "test_field", "before": "old", "after": "new"}},
    }
    cfg = SimpleNamespace(
        hubspot_test_contact="test-contact", hubspot_payment_property="test_field",
        hubspot_token="fixture", slack_token="fixture", slack_test_channel="test-channel",
    )

    def read_back(method, url, token, *, params):
        assert method == "GET"
        if url.startswith("https://api.hubapi.com/"):
            assert url.endswith("/test-contact")
            assert params == {"properties": "test_field"}
            return {"properties": {"test_field": value}}
        assert url == "https://slack.com/api/conversations.history"
        assert params["channel"] == "test-channel"
        unrelated = {"text": "Another test run"}
        matching = {"text": "IntegrateX test order recorded. Run fixture-run."}
        return {"ok": True, "messages": [unrelated] + [matching] * notifications}

    monkeypatch.setattr(verify_workflow, "settings", lambda: cfg)
    monkeypatch.setattr(verify_workflow, "request", read_back)
    if passes:
        verify_workflow.verify_provider_effects(result, before_approval=before_approval)
    else:
        with pytest.raises(RuntimeError, match="test property value|matching Slack notifications"):
            verify_workflow.verify_provider_effects(result, before_approval=before_approval)


def test_staging_provider_verifier_requires_operator_token(monkeypatch):
    monkeypatch.setattr(verify_workflow, "settings", lambda: SimpleNamespace(mode="staging", connector_mode="provider"))
    with pytest.raises(RuntimeError, match="standard input"):
        verify_workflow.verify("run_" + "0" * 32, 8000)



def test_hubspot_preflight_distinguishes_missing_property_from_null(monkeypatch):
    cfg = SimpleNamespace(hubspot_test_contact="test-contact", hubspot_payment_property="test_field",
                          hubspot_token="fixture")
    monkeypatch.setattr(verify_workflow, "settings", lambda: cfg)
    monkeypatch.setattr(verify_workflow, "request", lambda *args, **kwargs: {"properties": {"test_field": None}})
    assert verify_workflow.read_test_contact_property() is None
    monkeypatch.setattr(verify_workflow, "request", lambda *args, **kwargs: {"properties": {}})
    with pytest.raises(RuntimeError, match="configured test property"):
        verify_workflow.read_test_contact_property()


def test_slack_preflight_explains_missing_bot_membership(monkeypatch):
    cfg = SimpleNamespace(slack_token="fixture", slack_test_channel="test-channel")
    monkeypatch.setattr(verify_workflow, "settings", lambda: cfg)
    monkeypatch.setattr(verify_workflow, "request", lambda *args, **kwargs: {"ok": False, "error": "not_in_channel"})
    with pytest.raises(RuntimeError, match="Invite the Slack bot"):
        verify_workflow.read_test_channel_history(limit=1)


@pytest.mark.parametrize(("failure_kind", "expected_calls"), [("retry", 3), ("permanent", 1)])
def test_provider_read_retries_transient_errors_with_redacted_diagnostics(monkeypatch, failure_kind, expected_calls):
    calls = []

    def fail(method, *_args, **_kwargs):
        calls.append(method)
        raise verify_workflow.ConnectorFailure(failure_kind, "provider_transport_error", transport="ReadTimeout")

    monkeypatch.setattr(verify_workflow, "request", fail)
    monkeypatch.setattr(verify_workflow.time, "sleep", lambda _delay: None)
    with pytest.raises(RuntimeError, match=r"HubSpot test property read failed: provider_transport_error \(ReadTimeout\)"):
        verify_workflow.read_provider("HubSpot test property", "https://example.com", "fixture-token", params={})
    assert calls == ["GET"] * expected_calls
