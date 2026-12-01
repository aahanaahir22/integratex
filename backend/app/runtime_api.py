from __future__ import annotations

import hashlib
import logging
from time import perf_counter
from datetime import timedelta
from functools import lru_cache
from typing import Literal
from uuid import uuid4

import jwt
import stripe
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field, ValidationError
from prometheus_client import CONTENT_TYPE_LATEST
from redis import Redis
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .database import get_session
from .runtime_compiler import FLAGSHIP, UnsupportedPlan, compile_plan, persist_plan
from .runtime_config import settings
from .runtime_metrics import STRIPE_ACK, render_metrics
from .runtime_models import Approval, Attempt, Delivery, Event, Order, Outbox, Plan, Run, StubFault, now
from .runtime_tracing import traceparent, workflow_span
from .runtime_worker import record, schedule, stop

router = APIRouter(prefix="/api/runtime")
# Use the application server's configured handler for intake events at INFO level.
logger = logging.getLogger("uvicorn.error").getChild(__name__)


class Principal(BaseModel):
    sub: str = Field(min_length=1, max_length=128)
    org_id: str = Field(min_length=1, max_length=128)
    role: Literal["admin", "approver", "operator", "auditor", "developer"]


@lru_cache
def keys(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, timeout=3)


def identity(authorization: str = Header(default="", max_length=16384)) -> Principal:
    cfg = settings()
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "Bearer token required", headers={"WWW-Authenticate": "Bearer"})
    try:
        local = cfg.mode == "local" and cfg.local_signing_key
        key = cfg.local_signing_key if local else keys(cfg.jwks_url).get_signing_key_from_jwt(token).key
        data = jwt.decode(token, key, algorithms=["HS256"] if local else ["RS256"],
                          audience=cfg.audience, issuer=cfg.issuer,
                          options={"require": ["exp", "iss", "aud", "sub", "org_id", "role"]})
        return Principal.model_validate(data)
    except (jwt.PyJWTError, ValidationError, ValueError):
        raise HTTPException(401, "Bearer token verification failed", headers={"WWW-Authenticate": "Bearer"}) from None


class Payment(BaseModel):
    id: str = Field(pattern=r"^pi_[A-Za-z0-9_]+$", max_length=128)
    amount_received: int = Field(gt=0, le=99999999, strict=True)
    currency: str = Field(pattern=r"^[a-z]{3}$")


class Compile(BaseModel):
    prompt: str = Field(min_length=12, max_length=2000)


def tenant_run(session: Session, tenant: str, run_id: str, *, lock: bool = False) -> Run:
    query = select(Run).where(Run.id == run_id, Run.tenant == tenant)
    run = session.scalar(query.with_for_update() if lock else query)
    if run is None:
        raise HTTPException(404, "Execution not found")
    return run


@router.post("/webhooks/stripe")
async def stripe_webhook(
    request: Request,
    response: Response,
    stripe_signature: str = Header(default="", max_length=4096),
    session: Session = Depends(get_session),
):
    # Read with a limit before SDK parsing. Never store the raw request.
    started = perf_counter()
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 256_000:
            raise HTTPException(413, "Payload too large")
    try:
        event = stripe.Webhook.construct_event(bytes(raw), stripe_signature, settings().stripe_secret)
    except (ValueError, stripe.SignatureVerificationError):
        raise HTTPException(400, "Invalid Stripe event or signature") from None
    try:
        if event.get("livemode") is not False:
            raise HTTPException(400, "Only test-mode events are accepted")
        if event.get("type") != "payment_intent.succeeded":
            return {"status": "ignored"}
        event_id = event.get("id")
        if not isinstance(event_id, str) or not event_id.startswith("evt_") or len(event_id) > 128:
            raise HTTPException(422, "Invalid event ID")
        obj = event.data.object
        if obj.get("status") != "succeeded":
            raise HTTPException(422, "Payment intent is not successful")
        payment = Payment.model_validate(dict(obj))
    except (AttributeError, TypeError, ValidationError):
        raise HTTPException(422, "Invalid payment intent") from None
    from starlette.concurrency import run_in_threadpool
    with workflow_span("api", "stripe.intake") as span:
        try:
            result = await run_in_threadpool(
                accept_payment, session, event_id, payment, traceparent() if span is not None else None,
            )
        except SQLAlchemyError:
            STRIPE_ACK.labels("unavailable").observe(perf_counter() - started)
            raise HTTPException(503, "Durable intake unavailable") from None
        if span is not None:
            span.set_attribute("integratex.run_id", result["runId"])
            span.set_attribute("integratex.intake_result", result["status"])
    elapsed = perf_counter() - started
    STRIPE_ACK.labels(result["status"]).observe(elapsed)
    response.status_code = 202 if result["status"] == "accepted" else 200
    logger.info("stripe_intake run_id=%s status=%s duration_ms=%.2f",
                result["runId"], result["status"], elapsed * 1000)
    return result


def accept_payment(session: Session, event_id: str, payment: Payment, parent: str | None = None) -> dict:
    cfg = settings()
    tenant = cfg.stripe_tenant
    with session.begin():
        key = int.from_bytes(hashlib.sha256(f"{tenant}:{event_id}".encode()).digest()[:8], "big", signed=True)
        session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})
        delivery = session.get(Delivery, (tenant, event_id))
        if delivery:
            return {"status": "duplicate", "runId": delivery.run_id}
        proposed = "run_" + uuid4().hex
        plan_id = persist_plan(session, tenant, compile_plan(FLAGSHIP))
        payload = {"amount_minor": payment.amount_received, "currency": payment.currency}
        if parent:
            payload["_traceparent"] = parent
        statement = insert(Run).values(
            id=proposed, tenant=tenant, payment_id=payment.id, plan_id=plan_id,
            payload=payload,
            connector_mode=cfg.connector_mode, status="queued", step="order", cycle=0, created_at=now(),
        ).on_conflict_do_nothing(index_elements=[Run.tenant, Run.payment_id]).returning(Run.id)
        run_id = session.scalar(statement)
        if run_id:
            schedule(session, run_id)
            record(session, run_id, "webhook_verified")
            record(session, run_id, "payment_normalized")
        else:
            run_id = session.scalar(select(Run.id).where(Run.tenant == tenant, Run.payment_id == payment.id))
        session.add(Delivery(tenant=tenant, event_id=event_id, run_id=run_id))
        return {"status": "accepted" if run_id == proposed else "duplicate", "runId": run_id}


@router.post("/workflows")
def compile_endpoint(body: Compile, who: Principal = Depends(identity), session: Session = Depends(get_session)):
    if who.role not in {"admin", "developer", "operator"}:
        raise HTTPException(403, "Compiler access required")
    try:
        graph = compile_plan(body.prompt)
    except UnsupportedPlan as exc:
        raise HTTPException(422, detail={"code": exc.status, "message": str(exc)}) from None
    with session.begin():
        plan_id = persist_plan(session, who.org_id, graph)
    return {"id": plan_id, **graph}


@router.get("/workflows/{plan_id}")
def workflow(plan_id: str, who: Principal = Depends(identity), session: Session = Depends(get_session)):
    plan = session.scalar(select(Plan).where(Plan.id == plan_id, Plan.tenant == who.org_id))
    if plan is None:
        raise HTTPException(404, "Workflow not found")
    return {"id": plan.id, **plan.graph}


def overview(run: Run) -> dict:
    return {
        "id": run.id, "workflowId": run.plan_id, "status": run.status, "step": run.step,
        "createdAt": run.created_at, "finishedAt": run.finished_at, "connectorMode": run.connector_mode,
    }


@router.get("/runs")
def list_runs(who: Principal = Depends(identity), session: Session = Depends(get_session)):
    runs = session.scalars(select(Run).where(Run.tenant == who.org_id).order_by(Run.created_at.desc()).limit(30))
    return [overview(run) for run in runs]


@router.get("/runs/{run_id}")
def receipt(run_id: str, who: Principal = Depends(identity), session: Session = Depends(get_session)):
    # A repeatable-read snapshot gives the UI one coherent view while the worker moves through steps.
    session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
    run = tenant_run(session, who.org_id, run_id)
    plan = session.get(Plan, run.plan_id)
    approval = session.get(Approval, run.id)
    order = session.scalar(select(Order).where(Order.run_id == run.id))
    queued = session.get(Outbox, run.id) if run.status in {"queued", "retrying"} else None
    attempts = session.scalars(select(Attempt).where(Attempt.run_id == run.id).order_by(Attempt.started_at)).all()
    events = session.scalars(select(Event).where(Event.run_id == run.id).order_by(Event.id)).all()
    return {
        **overview(run), "queueDueAt": queued.due_at if queued else None, "version": plan.version, "operations": plan.graph["operations"],
        "approval": {"status": approval.status, "change": approval.proposal,
                     "createdAt": approval.created_at, "decidedAt": approval.decided_at} if approval else None,
        "order": {"amountMinor": order.amount_minor, "currency": order.currency} if order else None,
        "attempts": [{"step": row.step, "number": row.number, "status": row.status, "detail": row.detail,
                      "startedAt": row.started_at, "finishedAt": row.finished_at} for row in attempts],
        "events": [{"kind": event.kind, "at": event.created_at, **event.detail} for event in events],
    }


@router.post("/runs/{run_id}/decision/{decision}")
def decide(run_id: str, decision: Literal["approved", "rejected"],
           who: Principal = Depends(identity), session: Session = Depends(get_session)):
    if who.role not in {"admin", "approver"}:
        raise HTTPException(403, "Approver role required")
    with session.begin():
        run = tenant_run(session, who.org_id, run_id, lock=True)
        approval = session.get(Approval, run.id)
        if not approval:
            raise HTTPException(409, "Approval is unavailable")
        if approval.status == decision:
            return {"status": decision}
        if approval.status != "pending" or run.status != "waiting_approval":
            raise HTTPException(409, "Approval has already been decided")
        approval.status, approval.decided_by, approval.decided_at = decision, who.sub, now()
        record(session, run.id, "approval_decided", decision=decision, actor=who.sub, step=run.step)
        if decision == "approved":
            run.status = "queued"
            schedule(session, run.id)
        else:
            stop(session, run, "rejected")
    return {"status": decision}


@router.post("/runs/{run_id}/replay")
def replay(run_id: str, who: Principal = Depends(identity), session: Session = Depends(get_session)):
    if who.role not in {"admin", "operator"}:
        raise HTTPException(403, "Operator role required")
    with session.begin():
        run = tenant_run(session, who.org_id, run_id, lock=True)
        if run.status != "failed":
            raise HTTPException(409, "Only verified failed jobs may be replayed")
        run.status, run.finished_at, run.cycle = "queued", None, run.cycle + 1
        schedule(session, run.id)
        record(session, run.id, "replay_requested", actor=who.sub, step=run.step)
    return {"status": "queued"}


@router.post("/runs/{run_id}/fault/{scenario}", include_in_schema=False)
def set_fault(run_id: str, scenario: Literal["rate-limit", "rate-limit-persistent", "permanent", "timeout"],
              who: Principal = Depends(identity), session: Session = Depends(get_session)):
    if settings().mode != "local" or settings().connector_mode != "stub":
        raise HTTPException(404, "Fault injection unavailable")
    if who.role != "admin":
        raise HTTPException(403, "Administrator role required")
    with session.begin():
        run = tenant_run(session, who.org_id, run_id, lock=True)
        if run.status != "waiting_approval":
            raise HTTPException(409, "Choose a fault while the test run waits for approval")
        session.merge(StubFault(run_id=run.id, scenario=scenario))
        record(session, run.id, "fixture_configured", scenario=scenario)
    return {"scenario": scenario}


def operations_snapshot(session: Session, tenant: str) -> dict:
    threshold = now() - timedelta(minutes=10)
    status_counts = dict(session.execute(select(Run.status, func.count()).where(Run.tenant == tenant)
                                        .group_by(Run.status)).all())
    queue_count, oldest = session.execute(select(func.count(), func.min(Outbox.due_at)).join(
        Run, Run.id == Outbox.run_id).where(Run.tenant == tenant)).one()
    stuck = session.scalar(select(func.count()).select_from(Approval).join(Run, Run.id == Approval.run_id)
                           .where(Run.tenant == tenant, Approval.status == "pending", Approval.created_at < threshold))
    retries = session.scalar(select(func.count()).select_from(Attempt).join(Run, Run.id == Attempt.run_id)
                             .where(Run.tenant == tenant, Attempt.status == "retry"))
    return {"counts": status_counts, "queueDepth": queue_count, "retries": retries, "stuckApprovals": stuck,
            "oldestDueSeconds": max(0, (now() - oldest).total_seconds()) if oldest else 0}


@router.get("/operations")
def operations(who: Principal = Depends(identity), session: Session = Depends(get_session)):
    return operations_snapshot(session, who.org_id)


@router.get("/operations/metrics", response_class=Response)
def metrics(who: Principal = Depends(identity), session: Session = Depends(get_session)) -> Response:
    snapshot = operations_snapshot(session, who.org_id)
    return Response(
        render_metrics(snapshot, include_intake=who.org_id == settings().stripe_tenant),
        media_type=CONTENT_TYPE_LATEST,
        headers={"Cache-Control": "no-store"},
    )


def dependency_status(session: Session) -> None:
    session.execute(select(Plan.id).limit(1))
    redis = Redis.from_url(settings().redis_url, socket_connect_timeout=1, socket_timeout=1)
    if not all(redis.mget("integratex:dispatcher", "integratex:worker")):
        raise RuntimeError("Workflow process heartbeat is unavailable")
