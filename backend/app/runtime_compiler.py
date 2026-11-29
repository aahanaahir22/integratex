from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .runtime_models import Plan, now


@dataclass(frozen=True)
class Operation:
    id: str
    connector: str
    inputs: tuple[str, ...]
    output: str
    permissions: tuple[str, ...]
    risk: str
    approval: bool
    max_attempts: int
    source: str


VERSION = "stripe-orders-v1"
CONTRACTS = {
    "verified_event": {"id": "event ID", "type": "payment_intent.succeeded"},
    "payment": {"id": "payment intent ID", "amount_minor": "positive integer", "currency": "lowercase ISO currency"},
    "order": {"payment_id": "payment intent ID", "amount_minor": "positive integer", "currency": "lowercase ISO currency"},
    "proposal": {"recordId": "contact ID", "field": "property name", "before": "string or null", "after": "payment intent ID"},
    "crm_result": {"observed": "boolean"},
    "notification": {"observed": "boolean"},
}
REGISTRY = {
    "verify": Operation("verify", "stripe", (), "verified_event", (), "read", False, 1, "https://docs.stripe.com/webhooks/signature"),
    "normalize": Operation("normalize", "integratex", ("verified_event",), "payment", (), "read", False, 1, "https://docs.stripe.com/api/payment_intents/object"),
    "order": Operation("order", "postgresql", ("payment",), "order", (), "internal-write", False, 3, "https://www.postgresql.org/docs/17/sql-insert.html"),
    "propose": Operation("propose", "hubspot", ("order",), "proposal", ("crm.objects.contacts.read",), "read", False, 3, "https://developers.hubspot.com/docs/api-reference/crm-contacts-v3/guide"),
    "crm": Operation("crm", "hubspot", ("proposal",), "crm_result", ("crm.objects.contacts.write",), "external-write", True, 3, "https://developers.hubspot.com/docs/api-reference/crm-contacts-v3/guide"),
    "slack": Operation("slack", "slack", ("order",), "notification", ("chat:write",), "external-write", False, 3, "https://docs.slack.dev/reference/methods/chat.postMessage/"),
}
FLAGSHIP = "When Stripe payment succeeds, save the order in PostgreSQL, update the existing HubSpot contact after approval, and notify the sales team in Slack."


class UnsupportedPlan(ValueError):
    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status


def compile_plan(prompt: str) -> dict:
    lowered = prompt.lower()
    if re.search(r"\b(delete|refund|charge|export|salesforce|github|discord|email|mailchimp|google|notion|microsoft|skip|without|unless|never|not|instead)\b|n['’]t", lowered):
        raise UnsupportedPlan("unsupported", "Supported actions are saving an order, updating an existing HubSpot contact after approval and notifying Slack.")
    clauses = [x.strip() for x in re.split(r"[,;.!?]+|\b(?:and|then)\b", lowered) if x.strip()]
    accepted = (
        r"(?:when|after|on) (?:a |the )?stripe (?:test )?(?:payment (?:succeeds|is successful|has succeeded)|payment_intent(?: succeeded)?)",
        r"(?:save|persist|store|record|create|write|insert) (?:the |an? )?(?:purchase |payment )?order(?: (?:in|into|to) postgresql)?",
        r"(?:update|change|modify|edit|upsert) (?:the |an? )?(?:existing )?hubspot(?: crm)? contact(?: (?:after|with) (?:human )?approval)?",
        r"(?:notify|alert|message) (?:the )?(?:sales team |team )?(?:in |on )?slack",
        r"(?:send|post) (?:a |the )?(?:test )?(?:notification|message)(?: (?:to|in|on) slack)",
        r"verify (?:the )?(?:stripe )?webhook(?: signature)?",
        r"retry (?:temporary|transient) failures",
        r"(?:require|ask for|wait for) (?:human )?approval(?: before updating (?:the |an? )?(?:existing )?hubspot contact)?",
    )
    stripe = any(re.fullmatch(accepted[0], clause) for clause in clauses)
    order = any(re.fullmatch(accepted[1], clause) for clause in clauses)
    if not stripe or not order:
        raise UnsupportedPlan("clarification_required", "Specify a successful Stripe payment and saving the order.")
    if any(not any(re.fullmatch(pattern, clause) for pattern in accepted) for clause in clauses):
        raise UnsupportedPlan("unsupported", "An instruction falls outside the supported Stripe order workflow.")
    crm = any(re.fullmatch(accepted[2], clause) for clause in clauses)
    slack = any(re.fullmatch(pattern, clause) for pattern in accepted[3:5] for clause in clauses)
    if not crm and any(re.fullmatch(accepted[7], clause) for clause in clauses):
        raise UnsupportedPlan("clarification_required", "Specify the HubSpot change that should require approval.")
    ids = ["verify", "normalize", "order"]
    if crm:
        ids.extend(["propose", "crm"])
    if slack:
        ids.append("slack")
    operations = []
    provided: set[str] = set()
    for step in ids:
        entry = REGISTRY[step]
        if not set(entry.inputs) <= provided or entry.output in provided:
            raise RuntimeError("Invalid registry dependencies")
        operation = asdict(entry)
        operation["dependsOn"] = [prior["id"] for prior in operations if prior["output"] in entry.inputs]
        if step == "slack" and crm:
            operation["dependsOn"].append("crm")
        operation["inputSchemas"] = {name: CONTRACTS[name] for name in entry.inputs}
        operation["outputSchema"] = CONTRACTS[entry.output]
        operation["evidenceVersion"] = VERSION
        operation["permissionStatus"] = "verify with connector at runtime" if entry.permissions else "not required"
        operations.append(operation)
        provided.add(entry.output)
    return {
        "version": VERSION,
        "operations": operations,
        "sourcePrompt": prompt,
        "executionBinding": "stripe-test-webhook" if prompt == FLAGSHIP else "preview",
    }


def persist_plan(session: Session, tenant: str, graph: dict) -> str:
    material = json.dumps([tenant, graph], sort_keys=True, separators=(",", ":"))
    plan_id = "wf_" + hashlib.sha256(material.encode()).hexdigest()[:48]
    session.execute(insert(Plan).values(
        id=plan_id, tenant=tenant, version=graph["version"], graph=graph, created_at=now(),
    ).on_conflict_do_nothing(index_elements=[Plan.id]))
    return plan_id
