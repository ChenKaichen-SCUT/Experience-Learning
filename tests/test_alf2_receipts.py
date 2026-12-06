"""Post-admission regression checks. These run without any model or environment."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from alf0_model import Technical
from alf1_run import act
from alf2_common import P, save
from alf2_learn import merged, unpack
from alf2_recovery import probe_choices
from alf2_run import verify_assets
from alf2_scores import classify, milestones, paired


class Receipts(unittest.TestCase):
    def test_uncertain_environment_never_dispatched(self):
        with TemporaryDirectory() as temp:
            d = Path(temp)
            save(d / "d001.send.json", {})
            with self.assertRaises(Technical):
                act(None, d, "d001", "action", "look", {})

    def test_fictional_provenance_cannot_turn_into_empty_body(self):
        document = {
            "rules": [
                dict(
                    when="one",
                    do="two",
                    check="three",
                    **{"except": "four"},
                    source_ids=["imaginary"],
                )
            ]
        }
        with self.assertRaisesRegex(ValueError, "invalid provenance"):
            merged(document, set())
        self.assertEqual(merged({"rules": []}, set()), "")

    def test_failed_pair_gate_before_environment(self):
        if (P / "asset_freeze.json").exists():
            self.skipTest("paired assets exist")
        with patch("alf2_run.Worker", side_effect=AssertionError):
            with self.assertRaises(FileNotFoundError):
                verify_assets()

    def test_public_category_with_missing_outcome(self):
        self.assertEqual(classify(None, False), "unknown")
        d = paired([dict(kind=1, floor="f", G=True, L=None)], "G", "L", False)
        self.assertEqual(d["worst_best"], [-1, 0])
        self.assertIsNone(d["difference"])

    def test_same_instance_is_required(self):
        raw = [
            dict(command=c)
            for c in [
                "take item 1 from box 1",
                "cool item 1 with fridge 1",
                "take item 2 from box 1",
                "move item 2 to box 2",
            ]
        ]
        es = [
            dict(d=i + 1, goal_events=[tag])
            for i, tag in enumerate(
                [
                    "target_pickup",
                    "required_processing",
                    "target_pickup",
                    "target_placed_in_requested_destination",
                ]
            )
        ]
        self.assertFalse(milestones(5, raw, es)["complete_observed_substeps"])
        raw[-1]["command"] = "move item 1 to box 2"
        self.assertTrue(milestones(5, raw, es)["complete_observed_substeps"])

    def test_duplicate_layout_probe_not_added(self):
        rows = []
        cp = {}
        for c in ("C01", "C02"):
            for a in ("O", "L"):
                win = (c == "C01") == (a == "L")
                rows.append(
                    dict(
                        run=c + "-" + a,
                        status="won" if win else "budget_exhausted",
                        goal_progress=[(4, ["target_pickup"])] if win else [],
                    )
                )
                cp[c + "-" + a] = [dict(type="R3", at=3, censored=False)]
        self.assertEqual(len(probe_choices(rows, cp, dict(C01="same", C02="same"))), 1)

    def test_schema_failure_and_semantic_failure_remain_distinct(self):
        with self.assertRaises(ValueError):
            unpack('{"rules":[]} }')
        self.assertEqual(unpack('{"rules":[]}'), {"rules": []})


if __name__ == "__main__":
    unittest.main()
