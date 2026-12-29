"""Verify published IntegrateX benchmark artifacts without starting services."""
from __future__ import annotations

import gzip
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs" / "benchmarks" / "scaling"
SUSTAINED_SHA256 = "d8ae12c7ed23c8e17edf5c0c08e56e929c842e7c370d95132e6fd2cb6822b057"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_sustained(directory=EVIDENCE):
    parts = sorted(directory.glob("sustained40.json.gz.part-*"))
    expected = [f"sustained40.json.gz.part-{i:02d}" for i in range(10)]
    require([part.name for part in parts] == expected, "Sustained archive chunks missing or unexpected")
    compressed = b"".join(part.read_bytes() for part in parts)
    require(hashlib.sha256(compressed).hexdigest() == SUSTAINED_SHA256,
            "Sustained archive SHA-256 mismatch")
    return json.loads(gzip.decompress(compressed))


def percentiles(values):
    require(values and all(math.isfinite(v) and v >= 0 for v in values), "Invalid latency observations")
    ordered = sorted(values)
    return {f"p{p}": round(ordered[math.ceil(len(ordered) * p / 100) - 1], 3)
            for p in (50, 95, 99)}


def verify_sustained(report):
    summary = report["summary"]
    require(report["environment"]["connector_mode"] == "stub", "Unexpected connector mode")
    require(summary["duration_seconds"] == 600 and summary["offered_per_sec"] == 40,
            "Unexpected workload duration or rate")
    measured = [r for r in report["requests"] if r["phase"] == "sustain"]
    warmup = [r for r in report["requests"] if r["phase"] == "warmup"]
    require(len(measured) == 24000 and len(warmup) == 100
            and len(report["requests"]) == len(measured) + len(warmup), "Unexpected request cohort")
    require(all(r["status"] == 202 for r in measured), "Measured acknowledgment failure")
    ids = [r["run_id"] for r in measured]
    require(len(set(ids)) == len(ids), "Duplicate run IDs in measured cohort")
    runs = [report["runs"][run_id] for run_id in ids]
    require(all(r["status"] == "completed" for r in runs), "Unfinished measured workflow")
    require(summary["status_counts"] == {"202": len(measured)}
            and summary["completed_after_drain"] == len(runs)
            and summary["unfinished"] == 0 and summary["http_errors"] == 0
            and summary["dropped"] == 0, "Sustained summary does not reconcile")
    require(summary["acknowledged_per_sec"] == len(measured) / summary["duration_seconds"],
            "Acknowledged rate does not reconcile")
    for field, observations in (
        ("ack_ms", [r["ms"] for r in measured]),
        ("automated_ms", [r["automated_ms"] for r in runs]),
        ("approval_ms", [r["approval_ms"] for r in runs]),
    ):
        require(percentiles(observations) == summary[field], f"{field} percentiles do not reconcile")
    return {"measured_requests": len(measured), "completed_workflows": len(runs),
            "ack_p95_ms": summary["ack_ms"]["p95"], "automated_p95_ms": summary["automated_ms"]["p95"]}


def verify_duplicate(report):
    require(report["environment"]["connector"] == "stub", "Unexpected resilience connector mode")
    duplicate = report["resilience"]["duplicate"]
    deliveries = duplicate["deliveries"]
    counts = Counter(r["run_id"] for r in deliveries)
    require(len(deliveries) == 1000 and len(counts) == 100 and set(counts.values()) == {10},
            "Duplicate-delivery cohort does not reconcile")
    require(Counter(r["status"] for r in deliveries) == {202: 100, 200: 900},
            "Unexpected delivery acknowledgments")
    replays = duplicate["post_completion_replays"]
    require(len(replays) == 100 and {r["run_id"] for r in replays} == set(counts)
            and all(r["status"] == 200 for r in replays), "Unexpected completion replays")
    require(duplicate["states"] == dict.fromkeys(counts, "completed"), "Unexpected run completion states")
    require(duplicate["orders"] == 100 and duplicate["effects"] == {"crm": 100, "slack": 100},
            "Recorded orders or effect counts do not reconcile")
    require(duplicate["before_approval"]["effects"] == {}, "Effects were recorded before approval")
    decisions = duplicate["decisions"]
    require(len(decisions) == 100 and {d["run_id"] for d in decisions} == set(counts)
            and all(d["detail"]["decision"] == "approved" for d in decisions), "Invalid approval records")
    return {"deliveries": len(deliveries), "unique_runs": len(counts), "recorded_orders": duplicate["orders"],
            "recorded_effects": duplicate["effects"], "post_completion_replays": len(replays)}


def verify_query_counts(report):
    totals = {}
    for phase in ("base40", "after40"):
        groups = report[phase]
        calls = [row["calls"] for key in ("run_primary_key", "attempt_primary_key") for row in groups[key]]
        require(all(type(v) is int and v >= 0 for v in calls), "Invalid query counts")
        totals[phase] = sum(calls)
    require(totals == {"base40": 10800, "after40": 1800}, "Matched query counts do not reconcile")
    return totals


def main():
    sustained = verify_sustained(read_sustained())
    with gzip.open(EVIDENCE / "optimized-resilience.json.gz", "rt", encoding="utf-8") as file:
        duplicate = verify_duplicate(json.load(file))
    query = verify_query_counts(json.loads((EVIDENCE / "matched-primary-key-reads.json").read_text()))
    print(json.dumps({"scope": "archived local fixture evidence only",
                      "sustained": sustained, "duplicate": duplicate, "query_counts": query}, indent=2))


if __name__ == "__main__":
    main()
