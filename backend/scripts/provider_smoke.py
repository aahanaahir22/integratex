"""Verify one isolated Stripe, HubSpot, and Slack test run on a disposable runner."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from queue import Empty, Queue
from threading import Thread
from uuid import uuid4

import httpx
import stripe
from sqlalchemy import func, select

from app.database import SessionLocal
from app.runtime_config import settings
from app.runtime_connectors import ConnectorFailure
from app.runtime_models import Delivery, Run
from scripts.local_fixture import token
from scripts.verify_workflow import (
    BASE, await_readiness, provider_preflight, read_test_contact_property, receipt, require, verify,
)

STRIPE_CLI = "/tmp/ix-stripe"
STRIPE_API = "https://api.stripe.com/v1"
WEBHOOK = f"{BASE}/webhooks/stripe"


def smoke_payment(event: dict, marker: str) -> str | None:
    if event.get("type") != "payment_intent.succeeded" or event.get("livemode") is not False:
        return None
    data = event.get("data", {}).get("object", {})
    if data.get("livemode") is False and data.get("metadata", {}).get("integratex_ci_test") == marker:
        return data.get("id")
    return None


@contextmanager
def stripe_relay(client: httpx.Client, marker: str):
    deliveries = Queue()

    class Receiver(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length", "0"))
                require(0 < length <= 256_000, "Invalid webhook size")
                body = self.rfile.read(length)
                signature = self.headers.get("Stripe-Signature", "")
                event = stripe.Webhook.construct_event(body, signature, settings().stripe_secret)
            except (ValueError, stripe.SignatureVerificationError, RuntimeError):
                self.send_error(400, "Invalid webhook")
                return
            payment_id = smoke_payment(event, marker)
            if not payment_id:
                self.send_response(200)
                self.end_headers()
                return
            try:
                response = client.post(WEBHOOK, content=body, headers={
                    "Content-Type": "application/json", "Stripe-Signature": signature,
                })
                deliveries.put((event["id"], payment_id, response))
                self.send_response(response.status_code)
                self.end_headers()
            except httpx.TransportError:
                self.send_error(502, "Local API unavailable")

    with HTTPServer(("127.0.0.1", 0), Receiver) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", deliveries
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def stripe_listener(url: str, env: dict):
    with subprocess.Popen([STRIPE_CLI, "--color", "off", "listen", "--events", "payment_intent.succeeded",
                           "--events-from", "@self", "--forward-to", url, "--skip-update"], env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as process:
        ready = Queue(maxsize=1)

        def drain_output():
            for line in process.stdout:
                if "Ready!" in line:
                    ready.put_nowait(settings().stripe_secret in line)
                    break
            else:
                ready.put_nowait(False)
            for _ in process.stdout:
                pass

        Thread(target=drain_output, daemon=True).start()
        try:
            try:
                started = ready.get(timeout=30)
            except Empty:
                started = False
            require(started, "Stripe CLI did not start with the expected signing secret")
            yield
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def next_delivery(deliveries: Queue):
    try:
        return deliveries.get(timeout=35)
    except Empty:
        raise RuntimeError("Stripe CLI did not forward the expected payment event") from None


def verify_persisted_event(event_id: str, payment_id: str, run_id: str):
    tenant = settings().stripe_tenant
    with SessionLocal() as db:
        run_count = db.scalar(select(func.count()).select_from(Run).where(
            Run.tenant == tenant, Run.payment_id == payment_id,
        ))
        delivery = db.get(Delivery, (tenant, event_id))
        require(run_count == 1 and delivery is not None and delivery.run_id == run_id,
                "Expected one persisted workflow and a delivery pointing to it")


def stripe_payment_error(response: httpx.Response) -> str:
    status = f"Stripe rejected creation of the test payment (HTTP {response.status_code})"
    try:
        error = response.json().get("error", {})
    except (ValueError, AttributeError):
        return status
    if not isinstance(error, dict):
        return status
    labels = [error.get(field) for field in ("type", "code", "decline_code")]
    labels = [label for label in labels if isinstance(label, str)
              and re.fullmatch(r"[a-z][a-z_]{2,59}", label)
              and not label.startswith(("sk_", "rk_", "pk_", "whsec_"))]
    if error.get("param") in ("amount", "currency", "customer", "description", "payment_method",
                              "payment_method_types", "return_url", "confirm"):
        labels.append(error["param"])
    return f"{status}: {', '.join(labels)}" if labels else status


def run(api_key: str, account_id: str, currency: str) -> dict:
    require(api_key.startswith(("sk_test_", "rk_test_")), "A Stripe sandbox API key is required")
    require(re.fullmatch(r"acct_[A-Za-z0-9]+", account_id) is not None, "Set the isolated Stripe account ID")
    require(re.fullmatch(r"[a-z]{3}", currency) is not None, "Set a valid Stripe sandbox currency")
    require(settings().mode == "local", "Run only on an isolated local-mode stack")
    marker = uuid4().hex
    with httpx.Client(base_url=STRIPE_API, auth=(api_key, ""), timeout=15, trust_env=False) as stripe_api, \
         httpx.Client(base_url="http://127.0.0.1:8000", timeout=10, trust_env=False) as client:
        account = stripe_api.get("/account")
        require(account.is_success and account.json().get("id") == account_id,
                "Stripe key could not read the isolated account or belongs to another account")
        test_card = "pm_card_in" if account.json().get("country") == "IN" and currency == "inr" else "pm_card_visa"
        await_readiness(client)
        provider_preflight()
        previous_value = read_test_contact_property()
        invalid = client.post(WEBHOOK, json={}, headers={"Stripe-Signature": "invalid"})
        require(invalid.status_code == 400, "Invalid webhook signature was not rejected")
        print("Passed Stripe account, provider read access, runtime readiness, and signature checks", file=sys.stderr)

        with stripe_relay(client, marker) as (relay, deliveries), \
             stripe_listener(relay, {**os.environ, "STRIPE_API_KEY": api_key}):
            created = stripe_api.post("/payment_intents", headers={"Idempotency-Key": f"ix-ci-{marker}"}, data={
                "amount": "12900", "currency": currency, "payment_method": test_card,
                "confirm": "true", "return_url": "https://127.0.0.1/stripe-sandbox-return",
                "description": "IntegrateX CI sandbox payment", "metadata[integratex_ci_test]": marker,
            })
            if not created.is_success:
                raise RuntimeError(stripe_payment_error(created))
            payment = created.json()
            require(payment.get("status") == "succeeded" and payment.get("livemode") is False,
                    "The test payment did not succeed")
            event_id, payment_id, ack = next_delivery(deliveries)
            require(payment_id == payment["id"] and ack.status_code == 202 and ack.json().get("status") == "accepted",
                    "Expected Stripe's sandbox delivery to create a workflow")
            run_id = ack.json()["runId"]
            verify_persisted_event(event_id, payment_id, run_id)
            pending = verify(run_id, 8000, before_approval=True)
            headers = {"Authorization": "Bearer " + token(role="approver")}
            waiting = receipt(client, run_id, "waiting_approval", headers)
            change = waiting["approval"]["change"]
            require(change["before"] == previous_value and change["after"] == payment_id,
                    "The proposal did not match the observed before value and sandbox payment")
            require(waiting["order"] == {"amountMinor": payment["amount_received"], "currency": currency},
                    "The persisted order did not match Stripe")
            print("Verified one order and a pending approval with no downstream effects", file=sys.stderr)

            decided = client.post(f"{BASE}/runs/{run_id}/decision/approved", headers=headers)
            require(decided.status_code == 200 and decided.json().get("status") == "approved",
                    "The sandbox approver could not approve the proposed update")
            completed = verify(run_id, 8000)
            require(completed["connectorAttempts"] == {"crm": 1, "slack": 1},
                    "Expected one successful attempt for each test connector")
            print("Read back the approved HubSpot value and the matching Slack message", file=sys.stderr)

            resent = subprocess.run([STRIPE_CLI, "events", "resend", "--confirm", event_id],
                                    env={**os.environ, "STRIPE_API_KEY": api_key},
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, timeout=25, check=False)
            require(resent.returncode == 0, "Stripe CLI could not request a resend of the sandbox event")
            replay_event, replay_payment, duplicate = next_delivery(deliveries)
            require((replay_event, replay_payment) == (event_id, payment_id) and duplicate.status_code == 200
                    and duplicate.json() == {"status": "duplicate", "runId": run_id},
                    "Stripe redelivery did not return the original workflow")
            verify_persisted_event(event_id, payment_id, run_id)
            require(verify(run_id, 8000) == completed, "Redelivery changed the completed receipt")
    return {
        "environment": "disposable GitHub Actions runner, local-mode Docker Compose",
        "stripeDelivery": "sandbox event forwarded and redelivered by Stripe CLI",
        "stripePayment": "succeeded in sandbox",
        "input": {"amountMinor": payment["amount_received"], "currency": currency},
        "initialHttpStatus": 202,
        "invalidSignatureHttpStatus": 400,
        "workflows": 1,
        "beforeApproval": pending,
        "afterApproval": {
            **completed, "webhook": "signed Stripe CLI sandbox event", "duplicateReturnedOriginalRun": True,
        },
        "redeliveryHttpStatus": 200,
        "receiptAndProviderReadbacksUnchangedAfterRedelivery": True,
    }


def main():
    stage = os.getenv("IX_STRIPE_SANDBOX_ACCOUNT", "")
    currency = os.getenv("IX_STRIPE_SANDBOX_CURRENCY", "inr")
    try:
        result = run(sys.stdin.readline().strip(), stage, currency)
    except ConnectorFailure as exc:
        sys.exit(f"Provider read failed: {exc.reason}")
    except RuntimeError as exc:
        sys.exit(str(exc))
    except (httpx.HTTPError, subprocess.TimeoutExpired, ValueError, KeyError) as exc:
        sys.exit(f"Provider verification failed: {type(exc).__name__}")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
