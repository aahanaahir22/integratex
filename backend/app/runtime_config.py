from __future__ import annotations

import os
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel

from .database import engine


class RuntimeSettings(BaseModel):
    mode: Literal["demo", "local", "staging"]
    stripe_secret: str = ""
    stripe_tenant: str = ""
    issuer: str = ""
    audience: str = ""
    jwks_url: str = ""
    local_signing_key: str = ""
    redis_url: str
    connector_mode: Literal["stub", "provider"] = "stub"
    hubspot_token: str = ""
    hubspot_test_contact: str = ""
    hubspot_payment_property: str = ""
    slack_token: str = ""
    slack_test_channel: str = ""

    def check(self) -> None:
        if self.mode == "demo":
            return
        if engine.dialect.name != "postgresql":
            raise RuntimeError("Managed workflow mode requires PostgreSQL")
        if not all((self.stripe_secret, self.stripe_tenant, self.issuer, self.audience)):
            raise RuntimeError("Configure the Stripe endpoint and token issuer/audience")
        if self.mode == "staging" and (not self.jwks_url.startswith("https://") or not self.issuer.startswith("https://")):
            raise RuntimeError("Staging requires HTTPS OIDC issuer and JWKS")
        if self.mode == "local" and (self.local_signing_key and len(self.local_signing_key) < 32):
            raise RuntimeError("Local signing key must contain at least 32 characters")
        if self.mode == "local" and not (self.local_signing_key or self.jwks_url):
            raise RuntimeError("Local mode needs a development signing key or an OIDC provider")
        if self.connector_mode == "provider" and not all((
            self.hubspot_token, self.hubspot_test_contact, self.hubspot_payment_property,
            self.slack_token, self.slack_test_channel,
        )):
            raise RuntimeError("Provider mode requires dedicated test contact, property and Slack channel")


@lru_cache
def settings() -> RuntimeSettings:
    return RuntimeSettings(
        mode=os.getenv("INTEGRATEX_MODE", "demo"),
        stripe_secret=os.getenv("IX_STRIPE_WEBHOOK_SECRET", ""),
        stripe_tenant=os.getenv("IX_STRIPE_TENANT", ""),
        issuer=os.getenv("IX_TOKEN_ISSUER", ""),
        audience=os.getenv("IX_TOKEN_AUDIENCE", ""),
        jwks_url=os.getenv("IX_JWKS_URL", ""),
        local_signing_key=os.getenv("IX_LOCAL_SIGNING_KEY", ""),
        redis_url=os.getenv("REDIS_URL", "redis://localhost:6379/0"),
        connector_mode=os.getenv("IX_CONNECTOR_MODE", "stub"),
        hubspot_token=os.getenv("IX_HUBSPOT_TOKEN", "").strip(),
        hubspot_test_contact=os.getenv("IX_HUBSPOT_TEST_CONTACT", ""),
        hubspot_payment_property=os.getenv("IX_HUBSPOT_PAYMENT_PROPERTY", ""),
        slack_token=os.getenv("IX_SLACK_TOKEN", "").strip(),
        slack_test_channel=os.getenv("IX_SLACK_TEST_CHANNEL", ""),
    )
