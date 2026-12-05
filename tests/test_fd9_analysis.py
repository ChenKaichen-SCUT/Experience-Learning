"""Offline endpoint, abstention/unknown and time-union checks, without API or retrieval."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from fd8_compare import exact_p, paired_interval, semantics
from fd8_metrics import costs, length, overlap
from fd9_results import boot
from fd9_score import source_range


class Comparison(unittest.TestCase):
    def test_all_paired_outcomes(self):
        observed = [
            semantics(a, b)
            for a, b in [
                (True, False),
                (False, True),
                (True, True),
                (False, False),
                (None, False),
                (True, None),
            ]
        ]
        self.assertEqual(
            observed,
            [
                "rescued",
                "regressed",
                "both_correct",
                "both_wrong",
                "unknown",
                "unknown",
            ],
        )
        self.assertEqual(exact_p(3, 0), 0.25)
        lo, hi = paired_interval(2, 1, 24)
        self.assertLess(lo, 1 / 24)
        self.assertGreater(hi, 1 / 24)
        self.assertIsNone(exact_p(0, 0))

    def test_paired_bootstrap_and_empty_denominator(self):
        self.assertIsNone(boot([]))
        self.assertEqual(boot([5, 5]), [5, 5])
        self.assertEqual(boot([1, 2, 3]), boot([1, 2, 3]))

    def test_interval_union_and_actual_costs(self):
        self.assertEqual(length([(0, 3), (2, 5)]), 5)
        self.assertEqual(overlap([(0, 3), (2, 5)], [(4, 7)]), 1)
        r = costs(
            [
                {
                    "status": "ok",
                    "cost_interval_usd": [0.01, 0.02],
                    "usage": {
                        "prompt_tokens": 2,
                        "completion_tokens": 1,
                        "total_tokens": 3,
                    },
                }
            ]
            * 2
        )
        self.assertEqual(r["usd_interval"], [0.02, 0.04])
        self.assertEqual(r["usage"]["total_tokens"], 6)

    def test_quote_with_distinct_source_words_is_rejected(self):
        self.assertIsNone(
            source_range("The original role is the curator", "The role was an owner")
        )
        self.assertEqual(source_range("role\n of artist", "role of artist"), [0, 15])

    def test_cross_branch_alignment_requires_the_same_source_and_actual_window(self):
        from fd9_evidence import first_match

        witness = {"doc": "source-a", "quote": "the requested field"}
        wrong_source = {
            "doc": "source-b",
            "text": "the requested field",
            "step": 1,
            "rank": 1,
        }
        hidden = {
            "doc": "source-a",
            "text": "a different section",
            "step": 2,
            "rank": 2,
        }
        actual = {
            "doc": "source-a",
            "text": "The  requested field appears",
            "step": 3,
            "rank": None,
        }
        self.assertIsNone(first_match([wrong_source, hidden], witness))
        self.assertEqual(first_match([wrong_source, hidden, actual], witness), actual)


if __name__ == "__main__":
    unittest.main()
