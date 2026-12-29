import copy
import gzip
import json
import unittest

from scripts.verify_benchmark_evidence import (
    EVIDENCE, read_sustained, verify_duplicate, verify_query_counts, verify_sustained,
)


class BenchmarkEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sustained = read_sustained()
        with gzip.open(EVIDENCE / "optimized-resilience.json.gz", "rt", encoding="utf-8") as file:
            cls.resilience = json.load(file)
        cls.query = json.loads((EVIDENCE / "matched-primary-key-reads.json").read_text())

    def test_committed_artifacts_reconcile(self):
        self.assertEqual(verify_sustained(self.sustained)["completed_workflows"], 24000)
        self.assertEqual(verify_duplicate(self.resilience)["recorded_orders"], 100)
        self.assertEqual(verify_query_counts(self.query), {"base40": 10800, "after40": 1800})

    def test_duplicate_measured_run_is_rejected(self):
        report = dict(self.sustained)
        requests = list(report["requests"])
        rows = [i for i, row in enumerate(requests) if row["phase"] == "sustain"]
        requests[rows[1]] = {**requests[rows[1]], "run_id": requests[rows[0]]["run_id"]}
        report["requests"] = requests
        with self.assertRaisesRegex(ValueError, "Duplicate run IDs"):
            verify_sustained(report)

    def test_inconsistent_latency_summary_is_rejected(self):
        report = dict(self.sustained)
        report["summary"] = copy.deepcopy(report["summary"])
        report["summary"]["ack_ms"]["p95"] = 1
        with self.assertRaisesRegex(ValueError, "ack_ms percentiles"):
            verify_sustained(report)

    def test_duplicate_order_count_is_rejected(self):
        report = copy.deepcopy(self.resilience)
        report["resilience"]["duplicate"]["orders"] = 101
        with self.assertRaisesRegex(ValueError, "orders or effect counts"):
            verify_duplicate(report)

    def test_inconsistent_query_count_is_rejected(self):
        report = copy.deepcopy(self.query)
        report["after40"]["run_primary_key"][0]["calls"] = 1799
        with self.assertRaisesRegex(ValueError, "Matched query counts"):
            verify_query_counts(report)
