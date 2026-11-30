import hashlib
import hmac
import json
import time
from types import SimpleNamespace

import httpx

from scripts import provider_smoke


def test_stripe_payment_error_reports_codes_without_provider_messages_or_payloads():
    response = httpx.Response(400, json={"error": {
        "type": "invalid_request_error", "code": "parameter_missing", "param": "return_url",
        "message": "contains a test resource identifier", "payment_intent": {"id": "pi_private"},
    }})
    assert provider_smoke.stripe_payment_error(response) == (
        "Stripe rejected creation of the test payment (HTTP 400): invalid_request_error, parameter_missing, return_url"
    )
    assert provider_smoke.stripe_payment_error(httpx.Response(503, text="Private provider response")) == (
        "Stripe rejected creation of the test payment (HTTP 503)"
    )


def test_relay_filters_unrelated_events_and_preserves_envelope(monkeypatch):
    secret = "whsec_only_a_fixture"
    monkeypatch.setattr(provider_smoke, "settings", lambda: SimpleNamespace(stripe_secret=secret))
    forwarded = []

    def accept(request):
        forwarded.append(request)
        return httpx.Response(202, json={"status": "accepted"})

    def deliver(client, relay, marker, *, valid=True, live=False):
        body = json.dumps({
            "id": "evt_candidate", "object": "event", "type": "payment_intent.succeeded", "livemode": live,
            "data": {"object": {"id": "pi_candidate", "livemode": live, "metadata": {"integratex_ci_test": marker}}},
        }).encode()
        timestamp = str(int(time.time()))
        digest = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
        signature = f"t={timestamp},v1={digest}" if valid else "invalid"
        response = client.post(relay, content=body, headers={"Stripe-Signature": signature})
        return response.status_code, body, signature

    with httpx.Client(base_url="http://127.0.0.1:8000", transport=httpx.MockTransport(accept)) as runtime, \
         httpx.Client(trust_env=False) as sender, provider_smoke.stripe_relay(runtime, "this-run") as (relay, deliveries):
        assert deliver(sender, relay, "other-run")[0] == 200
        assert deliver(sender, relay, "this-run", live=True)[0] == 200
        assert deliver(sender, relay, "this-run", valid=False)[0] == 400
        assert deliveries.empty()
        status, body, signature = deliver(sender, relay, "this-run")
        assert status == 202
        event_id, payment_id, response = deliveries.get_nowait()
        assert (event_id, payment_id, response.status_code) == ("evt_candidate", "pi_candidate", 202)
    assert len(forwarded) == 1
    assert forwarded[0].url.path == "/api/runtime/webhooks/stripe"
    assert forwarded[0].content == body
    assert forwarded[0].headers["Stripe-Signature"] == signature
