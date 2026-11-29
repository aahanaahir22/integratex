from types import SimpleNamespace
from unittest.mock import patch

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
