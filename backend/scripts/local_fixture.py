"""Generate signed test fixtures and short-lived development tokens."""
import argparse
import hashlib
import hmac
import json
import time
from uuid import uuid4

import httpx
import jwt

from app.runtime_config import settings


def token(role="admin", tenant=None):
    cfg = settings()
    if cfg.mode != "local" or not cfg.local_signing_key:
        raise RuntimeError("Local fixture tokens require local mode and a local signing key")
    return jwt.encode({"iss": cfg.issuer, "aud": cfg.audience, "sub": f"fixture-{role}",
                       "org_id": tenant or cfg.stripe_tenant, "role": role, "exp": int(time.time()) + 3600},
                      cfg.local_signing_key, algorithm="HS256")


def signed(payment, event=None, event_type="payment_intent.succeeded", live=False, *, timestamp=None):
    cfg = settings()
    if cfg.mode != "local":
        raise RuntimeError("Signed fixtures require local mode")
    body = json.dumps({"object": "event", "id": event or f"evt_{payment}", "type": event_type, "livemode": live,
                       "data": {"object": {"object": "payment_intent", "id": f"pi_{payment}", "status": "succeeded",
                                           "amount_received": 12900, "currency": "usd"}}}).encode()
    stamp = int(time.time()) if timestamp is None else timestamp
    digest = hmac.new(cfg.stripe_secret.encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()
    return {"content": body, "headers": {"Stripe-Signature": f"t={stamp},v1={digest}", "Content-Type": "application/json"}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["token", "send"])
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--payment", default=None)
    args = parser.parse_args()
    if args.action == "token":
        print(token())
    else:
        response = httpx.post(f"{args.url}/api/runtime/webhooks/stripe",
                              **signed(args.payment or uuid4().hex), timeout=10, trust_env=False)
        response.raise_for_status()
        print(response.json())


if __name__ == "__main__":
    main()
