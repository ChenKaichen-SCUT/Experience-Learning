"""Offline regressions for FD2 accounting, provenance and visible-window parsing."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fd2_control as ctl
from common import canonical, dump, read, sha
from fd2_retrieve import docs_from, postprocess, visible_docs


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.base = Path(self.scratch.name)
        for key, value in (
            ("FD", self.base / "work"),
            ("PROTO", self.base / "protocol"),
        ):
            self.enterContext(patch.object(ctl, key, value))
        self.enterContext(patch.object(ctl, "clock", return_value=1000.0))
        dump(
            ctl.PROTO / "plan.json",
            {
                "setup_cutoff_utc": "1970-01-01T00:20:00+00:00",
                "hard_cutoff_utc": "1970-01-01T01:00:00+00:00",
                "paid_attempts": 2,
                "search_attempts": 1,
                "budget_usd": 0.5,
            },
        )

    def ready(self):
        dump(ctl.FD / "system/ready.json", {"total_deadline_epoch": 2400.0})

    def test_no_actor_without_calibration(self):
        with self.assertRaises(RuntimeError):
            ctl.reserve("one", "http", {"purpose": "actor"})
        with self.assertRaises(ValueError):
            ctl.reserve("two", "http", {"purpose": "actor"}, setup=True)
        self.assertEqual(ctl.rows(), [])

    def test_only_free_metadata_during_model_preflight(self):
        ctl.reserve("meta", "http", {"purpose": "model_inventory"}, setup=True)
        ctl.settle("meta", status="ok", known_cost_usd=0)
        with self.assertRaises(RuntimeError):
            ctl.reserve("meta", "http", {"purpose": "model_inventory"}, setup=True)
        self.assertEqual(len(ctl.rows()), 1)

    def test_uncertain_receipt_holds_and_final_reserve(self):
        self.ready()
        ctl.reserve("r1", "http", {"purpose": "actor"}, 0.30, 0.04)
        with self.assertRaises(RuntimeError):
            ctl.reserve("parallel", "http", {"purpose": "actor"}, 0.01)
        ctl.settle("r1", status="unknown")
        with self.assertRaises(RuntimeError):
            ctl.reserve("r2", "http", {"purpose": "actor"}, 0.17, 0.04)
        ctl.reserve("r2", "http", {"purpose": "actor"}, 0.16, 0.04)
        ctl.settle("r2", status="ok", known_cost_usd=0.01)
        with self.assertRaises(RuntimeError):
            ctl.settle("r2", status="ok", known_cost_usd=0)
        with self.assertRaises(RuntimeError):
            ctl.reserve("r3", "http", {"purpose": "actor"})

    def test_original_deadline_and_seal(self):
        self.ready()
        self.assertEqual(ctl.deadline(), 2100)
        with (
            patch.object(ctl, "clock", return_value=2100.0),
            self.assertRaises(TimeoutError),
        ):
            ctl.reserve("late", "search", {"purpose": "local_replay"})
        dump(ctl.FD / "system/closed.json", {})
        with self.assertRaises(RuntimeError):
            ctl.reserve("closed", "search", {"purpose": "calibration"}, setup=True)

    def test_search_attempt_limit_includes_errors(self):
        ctl.reserve("one", "search", {"purpose": "calibration"}, setup=True)
        ctl.settle("one", status="error", known_cost_usd=0)
        with self.assertRaises(RuntimeError):
            ctl.reserve("two", "search", {"purpose": "calibration"}, setup=True)

    def test_bounds_use_utf8_body_and_maximum_output(self):
        encoded, bound, cost = ctl.conservative({"content": "练习", "max_tokens": 37})
        self.assertGreaterEqual(bound, len(encoded))
        self.assertEqual(
            cost, (ctl.D(bound) * ctl.D(".30") + 37 * ctl.D("1.20")) / 1000000
        )


class WindowsAndResultsTest(unittest.TestCase):
    def setUp(self):
        self.docs = [
            {"docid": str(i), "score": 0.5 - i / 10, "snippet": '测试 "{x}"\nline'}
            for i in range(5)
        ]

    def envelopes(self, items):
        return [{"type": "text", "text": json.dumps(item)} for item in items]

    def test_array_and_adjacent_blocks(self):
        for items in (self.docs, [self.docs]):
            wire = self.envelopes(items)
            self.assertEqual(docs_from(wire), self.docs)
            self.assertEqual(visible_docs("".join(b["text"] for b in wire)), self.docs)
        with self.assertRaises(ValueError):
            visible_docs("garbled")

    @unittest.skipUnless(
        (ROOT / "vendor/finder/src/search_ttl/agent/fd2_mcp_output.py").is_file(),
        "private upstream checkout absent",
    )
    def test_actual_upstream_postprocessor_with_synthetic_only(self):
        for items in (self.docs, [self.docs]):
            pp = postprocess(self.envelopes(items))
            self.assertEqual(visible_docs(pp.tool_str), self.docs)

    def test_invalid_top_five_is_rejected(self):
        for docs in (self.docs[:4], [self.docs[0]] * 5):
            with self.assertRaises(ValueError):
                docs_from(self.envelopes(docs))

    def test_pair_denominator_and_transition_from_scores(self):
        base = ROOT / "reports/fd2"
        if not (base / "paired_results.jsonl").exists():
            self.skipTest("Paired outcomes have not been exported")
        pairs = [
            json.loads(l)
            for l in (base / "paired_results.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        self.assertEqual([p["case"] for p in pairs], ["V01", "V04", "V03"])
        for p in pairs:
            o, m = (p["arms"][k]["correct"] for k in ("O", "M"))
            self.assertEqual(p["transition"] == "unknown", o is None or m is None)

    def test_original_query_fingerprints(self):
        prior = [
            json.loads(l)
            for l in (ROOT / "reports/fd1/local_probes.redacted.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        compared = read(ROOT / "protocol/fd2/local_plan.json")["queries"]
        self.assertEqual(len(compared), 4)
        for q in compared:
            before = next(r for r in prior if r["call_id"] == q["id"])
            self.assertEqual(
                q["query_sha256"], before["ordered_actions"][0]["query_sha256"]
            )
            if (ctl.FD / "queries").exists():
                self.assertEqual(
                    q["query_sha256"],
                    sha(
                        read(ctl.FD / "queries" / (q["id"] + ".json"))["query"].encode()
                    ),
                )
                self.assertEqual(
                    q["prefix_hash"],
                    sha(canonical(read(ctl.FD / "prefixes" / (q["state"] + ".json")))),
                )


if __name__ == "__main__":
    unittest.main()
