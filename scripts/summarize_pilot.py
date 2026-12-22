"""Summarize manually attested, consented sandbox pilot sessions; no PII.

Input JSONL stays private. Publish only aggregate counts. This validates record
shape, not the independence or identity of the participants or provider proof.
"""
import argparse
import collections
import datetime as dt
import json
import pathlib
import re

CHECKS = {"signed_intake", "approval_pause", "provider_readbacks",
          "duplicate_same_run", "single_order", "single_effect_per_connector"}
FIELDS = {"session_code", "participant_code", "utc_date", "consented",
          "participant_kind", "environment", "checks", "operator_attested"}


def summarize(records):
    sessions, participants = set(), set()
    kinds = collections.Counter()
    passed = 0
    incomplete = 0
    missing_checks = collections.Counter()
    for row in records:
        if set(row) != FIELDS:
            raise ValueError("unexpected fields; never include contact details or provider identifiers")
        for key in ("session_code", "participant_code"):
            if not isinstance(row[key], str) or not re.fullmatch(r"[a-f0-9]{32}", row[key]):
                raise ValueError("use a randomly generated 32-hex code")
        if row["session_code"] in sessions:
            raise ValueError("duplicate session code")
        sessions.add(row["session_code"])
        dt.date.fromisoformat(row["utc_date"])
        if type(row["consented"]) is not bool or type(row["operator_attested"]) is not bool:
            raise ValueError("consent and attestation must be Boolean")
        if row["participant_kind"] not in {"external", "maintainer", "automated"}:
            raise ValueError("invalid participant kind")
        if row["environment"] not in {"provider_sandbox", "fixture"}:
            raise ValueError("invalid environment; never use live customer data")
        checks = row["checks"]
        if not isinstance(checks, dict) or set(checks) != CHECKS or any(type(v) is not bool for v in checks.values()):
            raise ValueError("checks must be six explicit Boolean outcomes")
        if not row["consented"]:
            kinds["excluded_no_consent"] += 1
            continue
        if row["participant_kind"] != "external" or row["environment"] != "provider_sandbox":
            kinds["excluded_maintainer_automated_or_fixture"] += 1
            continue
        if not row["operator_attested"]:
            kinds["excluded_unattested"] += 1
            continue
        kinds["included_sessions"] += 1
        participants.add(row["participant_code"])
        failed = [key for key, value in checks.items() if not value]
        missing_checks.update(failed)
        if failed:
            incomplete += 1
        else:
            passed += 1
    return {"scope": "operator-attested independent sandbox pilot; not production customers or real charges",
            "record_counts": dict(kinds), "reported_distinct_participant_codes": len(participants),
            "all_checks_passed": passed, "incomplete_or_failed": incomplete,
            "missing_or_failed_checks": dict(missing_checks),
            "limitation": "Codes and operator attestation are not independent proof of identity or provider events."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=pathlib.Path)
    parser.add_argument("--output", type=pathlib.Path, required=True)
    args = parser.parse_args()
    records = [json.loads(line) for line in args.input.read_text().splitlines() if line.strip()]
    report = summarize(records)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, indent=2, sort_keys=True))
