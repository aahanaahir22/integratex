"""Measure a bounded, open-loop fixture workload against a disposable local runtime."""
from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import os
import platform
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import httpx
from sqlalchemy import func, select, text

from app.database import SessionLocal
from app.runtime_config import settings
from app.runtime_models import Approval, Outbox, Run
from scripts.benchmark import decide, percentiles, request_event
from scripts.local_fixture import token

TERMINAL = {"completed", "failed", "review", "rejected"}


def sample(tenant, prefix):
    with SessionLocal() as db:
        cohort = (Run.tenant == tenant, Run.payment_id.startswith(f"pi_{prefix}"))
        states = dict(db.execute(select(Run.status, func.count()).where(*cohort).group_by(Run.status)).all())
        depth, delay = db.execute(
            select(func.count(), func.max(func.extract("epoch", func.now() - Outbox.due_at)))
            .select_from(Outbox).join(Run, Run.id == Outbox.run_id).where(*cohort)
        ).one()
        pending = db.scalars(select(Run.id).where(*cohort, Run.status == "waiting_approval")
                             .order_by(Run.created_at).limit(128)).all()
        return {"states": states, "queue_depth": depth, "oldest_due_ms": max(0, float(delay or 0) * 1000)}, pending


def finishes(tenant, prefix):
    with SessionLocal() as db:
        rows = db.execute(select(Run.id, Run.status, Run.created_at, Run.finished_at,
                                 Approval.created_at, Approval.decided_at)
                          .outerjoin(Approval, Approval.run_id == Run.id)
                          .where(Run.tenant == tenant, Run.payment_id.startswith(f"pi_{prefix}"))).all()
        results = {}
        for run_id, status, created, finished, proposed, decided in rows:
            item = {"status": status}
            if finished and proposed and decided:
                elapsed = (finished - created).total_seconds()
                approval = (decided - proposed).total_seconds()
                item.update(finished_at=finished.timestamp(), automated_ms=(elapsed - approval) * 1000,
                            approval_ms=approval * 1000)
            results[run_id] = item
        return results


def database_metrics():
    with SessionLocal() as db:
        config = dict(db.execute(text("""
            SELECT name, setting FROM pg_settings
            WHERE name IN ('server_version', 'max_connections', 'shared_buffers', 'synchronous_commit')
        """)).all())
        counters = db.execute(text("""
            SELECT xact_commit, xact_rollback, blks_read, blks_hit, deadlocks
            FROM pg_stat_database WHERE datname = current_database()
        """)).mappings().one()
        sql = {}
        if db.scalar(text("SELECT to_regclass('pg_stat_statements') IS NOT NULL")):
            rows = db.execute(text("""
                SELECT queryid, query, calls, total_exec_time, rows FROM pg_stat_statements
                WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
            """)).mappings()
            sql = {row["queryid"]: dict(row) for row in rows}
        return config, dict(counters), sql


def profile_delta(before, after):
    _, initial, previous = before
    settings_, final, recent = after
    queries = []
    for key, row in recent.items():
        old = previous.get(key, {})
        calls = row["calls"] - old.get("calls", 0)
        elapsed = row["total_exec_time"] - old.get("total_exec_time", 0)
        if calls > 0 and elapsed >= 0:
            queries.append({"query": " ".join(row["query"].split()), "calls": calls,
                            "total_ms": round(elapsed, 3), "average_ms": round(elapsed / calls, 4)})
    queries.sort(key=lambda row: row["total_ms"], reverse=True)
    return {"settings": settings_, "counters": {key: final[key] - val for key, val in initial.items()},
            "top_statements": queries[:18]}


def cpu_seconds(roots):
    if not roots:
        return {}
    processes = {}
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            fields = stat.read_text().rsplit(")", 1)[1].split()
        except (OSError, IndexError):
            continue
        processes[int(stat.parent.name)] = (int(fields[1]), int(fields[11]) + int(fields[12]))
    counters = {name: 0.0 for name in roots}
    names = {pid: name for name, pid in roots.items()}
    hz = os.sysconf("SC_CLK_TCK")
    for pid, (_, ticks) in processes.items():
        while pid in processes and pid not in names:
            pid = processes[pid][0]
        if pid in names:
            counters[names[pid]] += ticks / hz
    return counters


async def trial(client, auth, tenant, rate, duration, warmup, drain, roots, approval_poll_ms):
    prefix = "scale" + uuid4().hex[:10]
    requests = []
    samples = []
    tasks = set()
    drops = 0
    approval_errors = 0
    stop = asyncio.Event()
    origin = perf_counter()
    wall = datetime.now(timezone.utc).timestamp()
    before = await asyncio.to_thread(database_metrics)
    approval_slots = asyncio.Semaphore(16)
    next_sample = 0.0

    async def approve_one(run_id):
        nonlocal approval_errors
        async with approval_slots:
            try:
                await decide(client, auth, run_id, "approved")
            except httpx.HTTPError:
                approval_errors += 1

    async def approve_queue():
        nonlocal next_sample
        while not stop.is_set():
            state, waiting = await asyncio.to_thread(sample, tenant, prefix)
            elapsed = perf_counter() - origin
            if elapsed >= next_sample:
                samples.append({"second": round(elapsed, 3), **state, "cpu_seconds": cpu_seconds(roots)})
                next_sample += 1
            if waiting:
                await asyncio.gather(*(approve_one(run_id) for run_id in waiting))
            await asyncio.sleep(approval_poll_ms / 1000)

    async def send(index, phase, offset):
        lag = max(0, (perf_counter() - origin - offset) * 1000)
        result = await request_event(client, f"{prefix}{index}")
        requests.append({"phase": phase, "offset": round(offset, 4), "scheduler_lag_ms": round(lag, 3), **result})

    consumer = asyncio.create_task(approve_queue())
    index = 0
    for start, seconds, per_sec, phase in ((0, warmup, max(1, rate // 2), "warmup"),
                                           (warmup, duration, rate, "sustain")):
        for position in range(seconds * per_sec):
            offset = start + position / per_sec
            await asyncio.sleep(max(0, origin + offset - perf_counter()))
            if len(tasks) >= 64:
                drops += phase == "sustain"
            else:
                task = asyncio.create_task(send(index, phase, offset))
                tasks.add(task)
                task.add_done_callback(tasks.discard)
            index += 1
    until = origin + warmup + duration
    await asyncio.sleep(max(0, until - perf_counter()))
    await asyncio.gather(*list(tasks))
    expected = len({r["run_id"] for r in requests if r.get("run_id") and r["status"] == 202})
    deadline = until + drain
    while True:
        state, _ = await asyncio.to_thread(sample, tenant, prefix)
        if sum(count for status, count in state["states"].items() if status in TERMINAL) >= expected:
            break
        if perf_counter() >= deadline:
            break
        await asyncio.sleep(0.15)
    stop.set()
    await consumer
    after = await asyncio.to_thread(database_metrics)
    all_runs = await asyncio.to_thread(finishes, tenant, prefix)
    measured = [r for r in requests if r["phase"] == "sustain"]
    accepted = [r for r in measured if r["status"] == 202]
    completed = [all_runs[r["run_id"]] for r in accepted
                 if r["run_id"] in all_runs and all_runs[r["run_id"]]["status"] == "completed"]
    latest = max((row["finished_at"] for row in completed), default=wall)
    cutoff = wall + warmup + duration
    sampled = [p for p in samples if warmup <= p["second"] < warmup + duration]
    window = max(1, round(len(sampled) / 4))
    first = [p["queue_depth"] for p in sampled[:window]]
    last = [p["queue_depth"] for p in sampled[-window:]]
    mean_growth = sum(last) / max(1, len(last)) - sum(first) / max(1, len(first))
    summary = {
        "offered_per_sec": rate, "duration_seconds": duration, "warmup_seconds": warmup,
        "acknowledged_per_sec": round(len(accepted) / duration, 3),
        "completed_per_sec_in_window": round(sum(row["finished_at"] <= cutoff for row in completed) / duration, 3),
        "status_counts": dict(Counter(r["status"] for r in measured)),
        "dropped": drops, "http_errors": len(measured) - len(accepted), "approval_errors": approval_errors,
        "completed_after_drain": len(completed), "unfinished": len(accepted) - len(completed),
        "drain_seconds": round(max(0, latest - cutoff), 3),
        "ack_ms": percentiles([r["ms"] for r in accepted]),
        "automated_ms": percentiles([r["automated_ms"] for r in completed]),
        "approval_ms": percentiles([r["approval_ms"] for r in completed]),
        "scheduler_lag_ms": percentiles([r["scheduler_lag_ms"] for r in measured]),
        "peak_queue_depth": max((p["queue_depth"] for p in sampled), default=0),
        "peak_queue_age_ms": round(max((p["oldest_due_ms"] for p in sampled), default=0), 3),
        "queue_depth_growth": round(mean_growth, 3),
    }
    return {"summary": summary, "database": profile_delta(before, after),
            "samples": samples, "requests": requests, "runs": all_runs}


async def main(args):
    cfg = settings()
    if cfg.mode != "local" or cfg.connector_mode != "stub":
        raise SystemExit("Scale tests require a disposable local runtime using stub connectors")
    root_processes = dict((label, int(pid)) for label, pid in (item.split(":") for item in args.process))
    auth = {"Authorization": "Bearer " + token()}
    started = datetime.now(timezone.utc)
    async with httpx.AsyncClient(base_url=args.url, timeout=12, limits=httpx.Limits(max_connections=96),
                                 trust_env=False) as client:
        client_healthy = await client.get("/ready")
        client_healthy.raise_for_status()
        output = await trial(client, auth, cfg.stripe_tenant, args.rate, args.seconds, args.warmup, args.drain,
                             root_processes, args.approval_poll_ms)
    output["environment"] = {"commit": args.commit, "platform": platform.platform(), "python": platform.python_version(),
                             "broker": args.broker, "worker_concurrency": args.workers,
                             "logical_cpus_visible": os.cpu_count(), "connector_mode": cfg.connector_mode,
                             "approval_policy": f"poll every {args.approval_poll_ms}ms, up to 16 parallel authorized approvals"}
    output["started_at"] = started.isoformat()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(args.output, "wt") as target:
        json.dump(output, target, separators=(",", ":"))
    print(json.dumps(output["summary"]), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--broker", default="Redis")
    parser.add_argument("--rate", type=int, required=True)
    parser.add_argument("--seconds", type=int, default=25)
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--approval-poll-ms", type=int, default=100)
    parser.add_argument("--drain", type=int, default=60)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--process", action="append", default=[], metavar="LABEL:PID")
    parser.add_argument("--output", type=Path, required=True)
    parsed = parser.parse_args()
    if min(parsed.rate, parsed.seconds, parsed.approval_poll_ms) <= 0 or min(parsed.warmup, parsed.drain) < 0:
        parser.error("rate, seconds, and approval poll interval must be positive; warmup and drain must be non-negative")
    asyncio.run(main(parsed))
