from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Index, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def now() -> datetime:
    return datetime.now(timezone.utc)


class RuntimeBase(DeclarativeBase):
    pass


class Plan(RuntimeBase):
    __tablename__ = "ix_plans"
    __table_args__ = (UniqueConstraint("tenant", "id"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant: Mapped[str] = mapped_column(String(128), index=True)
    version: Mapped[str] = mapped_column(String(32))
    graph: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Run(RuntimeBase):
    __tablename__ = "ix_runs"
    __table_args__ = (UniqueConstraint("tenant", "payment_id"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant: Mapped[str] = mapped_column(String(128), index=True)
    payment_id: Mapped[str] = mapped_column(String(128))
    plan_id: Mapped[str] = mapped_column(ForeignKey("ix_plans.id"))
    payload: Mapped[dict] = mapped_column(JSON)
    connector_mode: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(24), default="queued")
    step: Mapped[str] = mapped_column(String(48), default="order")
    cycle: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Delivery(RuntimeBase):
    __tablename__ = "ix_deliveries"

    tenant: Mapped[str] = mapped_column(String(128), primary_key=True)
    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("ix_runs.id"), index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Outbox(RuntimeBase):
    __tablename__ = "ix_outbox"

    run_id: Mapped[str] = mapped_column(ForeignKey("ix_runs.id"), primary_key=True)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    queue_lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Order(RuntimeBase):
    __tablename__ = "ix_orders"

    tenant: Mapped[str] = mapped_column(String(128), primary_key=True)
    payment_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("ix_runs.id"), unique=True)
    amount_minor: Mapped[int]
    currency: Mapped[str] = mapped_column(String(3))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Approval(RuntimeBase):
    __tablename__ = "ix_approvals"

    run_id: Mapped[str] = mapped_column(ForeignKey("ix_runs.id"), primary_key=True)
    proposal: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[str | None] = mapped_column(String(128))


class Attempt(RuntimeBase):
    __tablename__ = "ix_attempts"

    run_id: Mapped[str] = mapped_column(ForeignKey("ix_runs.id"), primary_key=True)
    step: Mapped[str] = mapped_column(String(48), primary_key=True)
    number: Mapped[int] = mapped_column(primary_key=True)
    cycle: Mapped[int]
    status: Mapped[str] = mapped_column(String(24))
    detail: Mapped[str] = mapped_column(String(120), default="")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Event(RuntimeBase):
    __tablename__ = "ix_events"
    __table_args__ = (Index("ix_events_run_sequence", "run_id", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("ix_runs.id"))
    kind: Mapped[str] = mapped_column(String(48))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class StubEffect(RuntimeBase):
    __tablename__ = "ix_stub_effects"

    run_id: Mapped[str] = mapped_column(ForeignKey("ix_runs.id"), primary_key=True)
    step: Mapped[str] = mapped_column(String(48), primary_key=True)
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class StubFault(RuntimeBase):
    __tablename__ = "ix_stub_faults"

    run_id: Mapped[str] = mapped_column(ForeignKey("ix_runs.id"), primary_key=True)
    scenario: Mapped[str] = mapped_column(String(32))
