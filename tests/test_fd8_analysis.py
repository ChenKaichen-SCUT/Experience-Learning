"""Regression checks for evidence attribution and reserve admission using miniature records."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


class EvidenceTests(unittest.TestCase):
    def test_an_echoed_keyword_is_not_source_evidence(self):
        from fd8_common import wire
        from fd8_sourcecheck import exposure

        q = "a rare target"
        value = {"result": {"terms": [q], "matches": [], "doc_len": 100}}
        self.assertIsNone(exposure("G-D", wire(value), q))
        value["result"]["matches"] = [
            {"term": q, "context": "A witness mentions " + q + " here."}
        ]
        text = wire(value)
        pos = exposure("G-D", text, q)
        self.assertGreater(pos, text.index("context"))
        self.assertIn(q, text[:pos])

    def test_union_does_not_double_count_parallel_time(self):
        from fd8_metrics import length, overlap

        self.assertEqual(length([(0, 10), (3, 7), (8, 16)]), 16)
        self.assertEqual(overlap([(0, 10), (6, 15)], [(4, 6), (8, 12)]), 6)

    def test_o_only_gate_with_unknowns(self):
        from fd8_evaluate import reserve_trigger

        r = [{"correct": True, "status": "already_visible"} for _ in range(8)]
        r[0] = {"correct": False, "status": "hidden"}
        r[1] = {"correct": None, "status": "hidden"}
        self.assertTrue(reserve_trigger(r))
        r[1]["correct"] = False
        self.assertFalse(reserve_trigger(r))
        r[0]["status"] = "unknown"
        self.assertTrue(reserve_trigger(r))

    def test_scorability_and_preregistered_denominators(self):
        from fd8_compare import semantics

        self.assertEqual(semantics(True, None), "unknown")
        self.assertEqual(semantics(False, True), "regressed")
        self.assertEqual(semantics(True, False), "rescued")

    def test_small_paired_interval_includes_uncertainty_when_all_tied(self):
        from fd8_compare import binomial_limits, paired_interval

        self.assertIsNone(paired_interval(0, 0, 0))
        lower, upper = binomial_limits(0, 8, 0.05)
        self.assertEqual(lower, 0)
        self.assertAlmostEqual(upper, 1 - 0.025 ** (1 / 8))
        lo, hi = paired_interval(0, 0, 8)
        self.assertAlmostEqual(lo, -hi)
        self.assertGreater(hi, 0)
