"""Measure the local managed runtime over HTTP and check effects in PostgreSQL."""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import platform
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import httpx
from sqlalchemy import func, select

from app.database import SessionLocal
from app.runtime_compiler import FLAGSHIP
from app.runtime_models import Approval, Attempt, Event, Order, Outbox, Run, StubEffect
from scripts.local_fixture import signed, token


def percentiles(values):
    ordered = sorted(values)
    return {f"p{p}": round(ordered[math.ceil(len(ordered) * p / 100) - 1], 3) if ordered else None
            for p in (50, 95, 99)}


def snapshot(prefix):
    with SessionLocal() as db:
        ids = select(Run.id).where(Run.payment_id.startswith(f"pi_{prefix}"))
        rows = db.execute(select(Run.id, Run.status, Run.created_at, Run.finished_at, Approval.created_at.label("approval_created_at"),
                                 Approval.decided_at).outerjoin(Approval, Approval.run_id == Run.id)
                          .where(Run.payment_id.startswith(f"pi_{prefix}"))).all()
        return rows, db.scalar(select(func.count()).select_from(Outbox).where(Outbox.run_id.in_(ids)))


def effects(ids):
    with SessionLocal() as db:
        return {
            "orders": db.scalar(select(func.count()).select_from(Order).where(Order.run_id.in_(ids))),
            "effects": dict(db.execute(select(StubEffect.step, func.count()).where(
                StubEffect.run_id.in_(ids)).group_by(StubEffect.step)).all()),
            "attempt_counts": [dict(x) for x in db.execute(
                select(Attempt.step, Attempt.status, func.count().label("count")).where(Attempt.run_id.in_(ids))
                .group_by(Attempt.step, Attempt.status)).mappings()],
            "decisions": [dict(x) for x in db.execute(select(Event.run_id, Event.detail).where(
                Event.run_id.in_(ids), Event.kind == "approval_decided")).mappings()],
        }


async def request_event(client, payment):
    start = perf_counter()
    try:
        r = await client.post("/api/runtime/webhooks/stripe", **signed(payment))
        return {"status": r.status_code, "ms": (perf_counter() - start) * 1000,
                "run_id": r.json().get("runId")}
    except (httpx.HTTPError, ValueError):
        return {"status": 0, "ms": (perf_counter() - start) * 1000}


async def wait_runs(prefix, count, allowed):
    deadline = perf_counter() + 90
    while perf_counter() < deadline:
        rows, _ = await asyncio.to_thread(snapshot, prefix)
        if len(rows) >= count and all(r.status in allowed for r in rows):
            return rows
        await asyncio.sleep(0.1)
    return rows


async def decide(client, auth, run_id, decision, fixture=None):
    if fixture:
        r = await client.post(f"/api/runtime/runs/{run_id}/fault/{fixture}", headers=auth)
        r.raise_for_status()
    r = await client.post(f"/api/runtime/runs/{run_id}/decision/{decision}", headers=auth)
    r.raise_for_status()


async def resilience(client, auth, prefix):
    limiter = asyncio.Semaphore(20)
    async def send(payment):
        async with limiter:
            return await request_event(client, payment)
    duplicate_prefix = prefix + "dup"
    deliveries = await asyncio.gather(*[send(f"{duplicate_prefix}{i}") for _ in range(10) for i in range(100)])
    duplicates = await wait_runs(duplicate_prefix, 100, {"waiting_approval"})
    duplicate_ids = [row.id for row in duplicates]
    before_approval = effects(duplicate_ids)
    assert len(duplicates) == 100 and all(row.status == "waiting_approval" for row in duplicates)
    async def approve_duplicate(run_id):
        async with limiter:
            await decide(client, auth, run_id, "approved")
    await asyncio.gather(*(approve_duplicate(run_id) for run_id in duplicate_ids))
    duplicate_final = await wait_runs(duplicate_prefix, 100, {"completed", "failed", "review"})
    deliveries_after = await asyncio.gather(*(send(f"{duplicate_prefix}{i}") for i in range(100)))
    result = {"duplicate": {"deliveries": deliveries, "post_completion_replays": deliveries_after,
                            "before_approval": before_approval,
                            "states": {row.id: row.status for row in duplicate_final},
                            **effects(duplicate_ids)}}
    for name, count, fixture in (("approval", 100, None), ("rate_limit", 100, "rate-limit"),
                                 ("timeout", 10, "timeout"), ("permanent", 5, "permanent")):
        tag = prefix + name
        started = await asyncio.gather(*[send(f"{tag}{i}") for i in range(count)])
        waiting = await wait_runs(tag, count, {"waiting_approval"})
        assert len(waiting) == count and all(row.status == "waiting_approval" for row in waiting)
        before = effects([r.id for r in waiting])
        approved = [r.id for i, r in enumerate(waiting) if name != "approval" or i % 2 == 0]
        rejected = [r.id for r in waiting if r.id not in approved]
        async def guarded(item, action):
            async with limiter:
                await decide(client, auth, item, action, fixture)
        await asyncio.gather(*[guarded(x, "approved") for x in approved], *[guarded(x, "rejected") for x in rejected])
        final = await wait_runs(tag, count, {"completed", "rejected", "failed", "review"})
        ids = [r.id for r in final]
        with SessionLocal() as db:
            recovered = db.execute(select(Attempt.run_id, Attempt.started_at, Run.finished_at)
                                   .join(Run, Run.id == Attempt.run_id).where(
                                       Attempt.run_id.in_(ids), Attempt.step == "crm", Attempt.status == "retry",
                                       Run.status == "completed")).all()
        recovery_ms = [(finished - started_at).total_seconds() * 1000 for _, started_at, finished in recovered]
        after = effects(ids)
        dispositions = {r.id: r.status for r in final}
        result[name] = {"requests": started, "states": dispositions, "before_decision": before, "after": after,
                        "rejected_effects": effects(rejected)["effects"], "recovery_ms": recovery_ms,
                        "recovery_ms_summary": percentiles(recovery_ms),
                        "incorrectly_resumed": [x for x in rejected if dispositions.get(x) != "rejected"]}
    return result


async def sustained(client, auth, prefix, duration, rate, ramp):
    started_at = datetime.now(timezone.utc)
    samples = []
    sent = []
    approval_errors = []
    done = asyncio.Event()

    async def approve_queue():
        seen = set()
        next_sample = 0
        while not done.is_set():
            rows, backlog = await asyncio.to_thread(snapshot, prefix)
            elapsed = perf_counter() - start
            if elapsed >= next_sample:
                samples.append({"seconds": round(elapsed, 3), "due_jobs": backlog,
                                "approval_waiting": sum(r.status == "waiting_approval" for r in rows)})
                next_sample += 5
            pending = [row.id for row in rows if row.status == "waiting_approval" and row.id not in seen]
            outcomes = await asyncio.gather(*[decide(client, auth, run_id, "approved") for run_id in pending],
                                            return_exceptions=True)
            for run_id, outcome in zip(pending, outcomes):
                if outcome:
                    approval_errors.append(type(outcome).__name__)
                else:
                    seen.add(run_id)
            await asyncio.sleep(0.2)

    async def send(i, elapsed, phase):
        observation = await request_event(client, f"{prefix}{i}")
        sent.append({**observation, "seconds": elapsed, "phase": phase})

    start = perf_counter()
    consumer = asyncio.create_task(approve_queue())
    phases = [(ramp, max(1, rate // 3), "ramp"), (ramp, max(1, 2 * rate // 3), "ramp"),
              (duration, rate, "sustain")]
    dropped = 0
    index = 0
    tasks = set()
    offset = 0
    for seconds, arrival_rate, phase in phases:
        for position in range(seconds * arrival_rate):
            due = offset + position / arrival_rate
            await asyncio.sleep(max(0, start + due - perf_counter()))
            if len(tasks) >= 50:
                dropped += phase == "sustain"
            else:
                task = asyncio.create_task(send(index, due, phase))
                tasks.add(task)
                task.add_done_callback(tasks.discard)
            index += 1
        offset += seconds
    await asyncio.gather(*list(tasks))
    await asyncio.sleep(max(0, start + offset - perf_counter()))
    rows = await wait_runs(prefix, len(sent), {"completed", "failed", "review", "rejected"})
    done.set()
    await consumer
    sustained_start = phases[0][0] + phases[1][0]
    observations = [r for r in sent if r["phase"] == "sustain"]
    ids = {r["run_id"] for r in observations if r.get("run_id")}
    cutoff = started_at.timestamp() + offset
    end_to_end = []
    completed_within_window = 0
    for row in rows:
        if row.id in ids and row.status == "completed":
            completed_within_window += row.finished_at.timestamp() <= cutoff
            elapsed = (row.finished_at - row.created_at).total_seconds() * 1000
            waiting = (row.decided_at - row.approval_created_at).total_seconds() * 1000
            end_to_end.append({"run_id": row.id, "automated_ms": elapsed - waiting, "approval_wait_ms": waiting})
    backlog_points = [s["due_jobs"] for s in samples if sustained_start <= s["seconds"] <= offset]
    return {"offered_rate": rate, "ramp_seconds": 2 * ramp, "duration_seconds": duration,
            "ack_rate": sum(r["status"] == 202 for r in observations) / duration,
            "completion_rate_within_window": completed_within_window / duration,
            "completed_after_drain": len(end_to_end), "scheduled_drops": dropped,
            "error_rate": sum(r["status"] != 202 for r in observations) / max(len(observations), 1),
            "ack_ms": percentiles([r["ms"] for r in observations if r["status"] == 202]),
            "automated_ms": percentiles([r["automated_ms"] for r in end_to_end]),
            "approval_wait_ms": percentiles([r["approval_wait_ms"] for r in end_to_end]),
            "peak_sustained_backlog": max(backlog_points, default=0), "samples": samples,
            "requests": sent, "completions": end_to_end, "approval_errors": approval_errors}


async def compiler(client, auth):
    timings = []
    for i in range(-30, 600):
        prompt = FLAGSHIP if i % 3 == 0 else (
            "When Stripe payment succeeds, save the order in PostgreSQL."
            if i % 3 == 1 else "When Stripe payment succeeds, save the order in PostgreSQL and notify Slack.")
        start = perf_counter()
        response = await client.post("/api/runtime/workflows", json={"prompt": prompt}, headers=auth)
        if i >= 0:
            timings.append({"status": response.status_code, "ms": (perf_counter() - start) * 1000})
    return {"warmup": 30, "concurrency": 1, "requests": timings,
            "latency_ms": percentiles([r["ms"] for r in timings if r["status"] == 200])}


async def main(args):
    prefix = uuid4().hex[:10]
    auth = {"Authorization": "Bearer " + token()}
    result = {"started_at": datetime.now(timezone.utc).isoformat(),
              "environment": {"commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                              "python": platform.python_version(), "platform": platform.platform(),
                              "cpus_visible": os.cpu_count(), "postgres": os.getenv("IX_BENCH_PG_VERSION", "PostgreSQL via SQLAlchemy"),
                              "worker_concurrency": os.getenv("IX_BENCH_WORKERS", "4"),
                              "broker": os.getenv("IX_BENCH_REDIS_VERSION", "Redis"), "connector": "stub", "llm": "off"},
              "fixture_prefix": prefix}
    async with httpx.AsyncClient(base_url=args.url, timeout=15, limits=httpx.Limits(max_connections=60),
                                 trust_env=False) as client:
        if args.kind == "resilience":
            result["resilience"] = await resilience(client, auth, prefix)
        elif args.kind == "sustained":
            result["sustained"] = await sustained(client, auth, prefix, args.duration, args.rate, args.ramp)
        else:
            result["compiler"] = await compiler(client, auth)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(f"Saved {args.kind} to {args.output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["sustained", "resilience", "compiler"])
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--duration", type=int, default=600)
    parser.add_argument("--ramp", type=int, default=10)
    parser.add_argument("--rate", type=int, default=5)
    asyncio.run(main(parser.parse_args()))
