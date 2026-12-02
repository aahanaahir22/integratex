from __future__ import annotations

import hashlib
import logging
import random
import time
from datetime import timedelta

from celery.signals import heartbeat_sent
from redis import Redis

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .celery_app import celery_app
from .database import SessionLocal, engine
from .runtime_compiler import REGISTRY
from .runtime_config import settings
from .runtime_connectors import ConnectorFailure, apply_effect, effect_exists, proposal
from .runtime_models import Approval, Attempt, Event, Order, Outbox, Plan, Run, StubFault, now
from .runtime_tracing import traceparent, tracer, workflow_span

logger = logging.getLogger(__name__)
@heartbeat_sent.connect
def publish_worker_heartbeat(**kwargs):
    try:
        redis = Redis.from_url(settings().redis_url, socket_connect_timeout=0.5, socket_timeout=0.5)
        redis.set("integratex:worker", "ready", ex=10)
    except Exception as exc:
        logger.warning("worker_heartbeat_failed error_type=%s", type(exc).__name__)


SUSPENDED = {"waiting_approval", "review", "failed", "completed", "rejected"}
EXTERNAL = {"crm", "slack"}


def record(session: Session, run_id: str, kind: str, **detail) -> None:
    session.add(Event(run_id=run_id, kind=kind, detail=detail))
    logger.info("workflow_event run_id=%s kind=%s step=%s", run_id, kind, detail.get("step", ""))


def schedule(session: Session, run_id: str, delay: float = 0) -> None:
    due = now() + timedelta(seconds=delay)
    statement = insert(Outbox).values(run_id=run_id, due_at=due, queue_lease_until=None)
    session.execute(statement.on_conflict_do_update(
        index_elements=[Outbox.run_id], set_={"due_at": due, "queue_lease_until": None},
    ))


def stop(session: Session, run: Run, status: str) -> None:
    run.status = status
    if status in {"completed", "rejected", "failed"}:
        run.finished_at = now()
    session.execute(delete(Outbox).where(Outbox.run_id == run.id))
    record(session, run.id, status, step=run.step)


def dispatch_batch(batch_size: int = 32) -> int:
    with SessionLocal.begin() as session:
        rows = session.scalars(select(Outbox).where(
            Outbox.due_at <= now(),
            (Outbox.queue_lease_until.is_(None) | (Outbox.queue_lease_until <= now())),
        ).order_by(Outbox.due_at).limit(batch_size).with_for_update(skip_locked=True)).all()
        parents = {}
        if rows and tracer("dispatcher") is not None:
            parents = dict(session.execute(select(Run.id, Run.payload["_traceparent"].as_string())
                                           .where(Run.id.in_([row.run_id for row in rows]))).all())
        for item in rows:
            item.queue_lease_until = now() + timedelta(seconds=15)
            with workflow_span("dispatcher", "outbox.dispatch", parent=parents.get(item.run_id), run_id=item.run_id) as span:
                parent = traceparent() if span is not None else None
                options = {"headers": {"traceparent": parent}} if parent else {}
                execute_run.apply_async(args=[item.run_id], retry=False, **options)
            logger.info("outbox_dispatched run_id=%s", item.run_id)
        return len(rows)


def run_dispatcher() -> None:
    cfg = settings()
    cfg.check()
    if cfg.mode == "demo":
        raise RuntimeError("Dispatch requires managed workflow mode")
    redis = Redis.from_url(cfg.redis_url, socket_connect_timeout=1, socket_timeout=1)
    logger.info("outbox_dispatcher_started")
    heartbeat = 0.0
    while True:
        try:
            count = dispatch_batch()
            if time.monotonic() >= heartbeat:
                redis.set("integratex:dispatcher", "ready", ex=10)
                heartbeat = time.monotonic() + 2
        except Exception as exc:
            logger.warning("outbox_dispatch_failed error_type=%s", type(exc).__name__)
            time.sleep(1)
            continue
        if not count:
            time.sleep(0.1)


def claim(session: Session, run_id: str) -> tuple[Run, Attempt, bool] | None:
    run = session.get(Run, run_id)
    item = session.get(Outbox, run_id)
    if run is None or item is None or run.status in SUSPENDED or item.due_at > now():
        return None
    previous = session.scalar(select(Attempt).where(
        Attempt.run_id == run_id, Attempt.step == run.step,
    ).order_by(Attempt.number.desc()).limit(1))
    if previous and previous.status == "started":
        record(session, run.id, "interrupted_attempt", step=run.step, attempt=previous.number)
        return run, previous, True
    number = previous.number + 1 if previous else 1
    attempt = Attempt(run_id=run_id, step=run.step, number=number, cycle=run.cycle, status="started")
    session.add(attempt)
    run.status = "running"
    record(session, run_id, "step_started", step=run.step, attempt=number)
    return run, attempt, False


def next_step(session: Session, run: Run) -> str | None:
    plan = session.get(Plan, run.plan_id)
    executable = [op["id"] for op in plan.graph["operations"] if op["id"] not in {"verify", "normalize"}]
    index = executable.index(run.step) + 1
    return executable[index] if index < len(executable) else None


def reconcile(run: Run, step: str, change: dict) -> None:
    try:
        observed = effect_exists(run, step, change)
    except ConnectorFailure:
        raise ConnectorFailure("review", "provider_outcome_unverified") from None
    if not observed:
        raise ConnectorFailure("review", "provider_outcome_unverified")


def perform(session: Session, run: Run, step: str, number: int, interrupted: bool) -> None:
    if step == "order":
        session.execute(insert(Order).values(
            tenant=run.tenant, payment_id=run.payment_id, run_id=run.id,
            amount_minor=run.payload["amount_minor"], currency=run.payload["currency"], created_at=now(),
        ).on_conflict_do_nothing())
        return
    if step == "propose":
        session.add(Approval(run_id=run.id, proposal=proposal(run)))
        return
    decision = session.get(Approval, run.id)
    if step == "crm" and (decision is None or decision.status != "approved"):
        raise ConnectorFailure("review", "approval_missing")
    change = decision.proposal if decision else {}
    if interrupted and step in EXTERNAL:
        reconcile(run, step, change)
        return
    fault = session.get(StubFault, run.id)
    try:
        apply_effect(run, step, change, number, fault.scenario if fault else None)
    except ConnectorFailure as exc:
        if exc.kind != "uncertain":
            raise
        record(session, run.id, "reconciliation_started", step=step, reason=exc.reason)
        reconcile(run, step, change)


def process(session: Session, run: Run, attempt: Attempt, interrupted: bool) -> bool:
    # The session keeps these records after the claim commit. The run's advisory lock
    # serializes worker mutations until the effect and its outcome have been recorded.
    run_id, step, number = run.id, attempt.step, attempt.number
    try:
        perform(session, run, step, number, interrupted)
    except ConnectorFailure as exc:
        attempt.detail = exc.reason
        attempt.finished_at = now()
        used = session.scalar(select(func.count()).select_from(Attempt).where(
            Attempt.run_id == run_id, Attempt.step == step, Attempt.cycle == run.cycle,
        ))
        if exc.kind == "retry" and used < REGISTRY[step].max_attempts:
            attempt.status = "retry"
            run.status = "retrying"
            delay = max(exc.retry_after, min(30, 2 ** (used - 1) + random.random() / 4))
            schedule(session, run.id, delay)
            record(session, run.id, "retry_scheduled", step=step, attempt=number, reason=exc.reason)
        else:
            attempt.status = "review" if exc.kind == "review" else "failed"
            record(session, run.id, "step_stopped", step=step, attempt=number, reason=exc.reason)
            stop(session, run, attempt.status)
        return False
    attempt.status = "succeeded"
    attempt.finished_at = now()
    record(session, run.id, "step_succeeded", step=step, attempt=number)
    following = next_step(session, run)
    if following is None:
        stop(session, run, "completed")
        return False
    run.step = following
    if step == "propose":
        stop(session, run, "waiting_approval")
        return False
    run.status = "queued"
    return True


@celery_app.task(name="integratex.execute_run", acks_late=True, reject_on_worker_lost=True, ignore_result=True)
def execute_run(run_id: str) -> None:
    parent = (execute_run.request.headers or {}).get("traceparent")
    with workflow_span("worker", "workflow.execute", parent=parent, run_id=run_id):
        execute_claims(run_id)


def execute_claims(run_id: str) -> None:
    lock_id = int.from_bytes(hashlib.sha256(run_id.encode()).digest()[:8], "big", signed=True)
    with engine.connect() as connection:
        locked = connection.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": lock_id})
        connection.commit()
        if not locked:
            return
        try:
            with Session(bind=connection, expire_on_commit=False) as session:
                while True:
                    with session.begin():
                        claimed = claim(session, run_id)
                    if claimed is None:
                        break
                    with session.begin():
                        more = process(session, *claimed)
                    if not more:
                        break
        finally:
            connection.rollback()
            connection.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": lock_id})
            connection.commit()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_dispatcher()
