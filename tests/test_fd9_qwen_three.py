"""Regression checks for the user-directed stop and excluded-request accounting."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import fd9_qwen_release as release

from fd9_qwen_three import run_ids, verify_scoring_function
from fd9_qwen_three_report import ledger


class ThreeQuestionStop(unittest.TestCase):
    def test_pair_review_requires_all_selected_grades_and_rejects_excluded_case(self):
        ids = run_ids()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "system").mkdir()
            seal = root / "system/three-case-grades.json"
            (root / "three_case_stop.json").write_text(
                json.dumps(
                    {
                        "selected_cases_in_original_order": ["V01", "V02", "V03"],
                        "included_attempts": dict.fromkeys(ids, "sealed"),
                    }
                )
            )
            with patch.object(release, "WORK", root), patch.object(release, "P", root):
                for case, graded in (("V01", ids[:-1]), ("V04", ids)):
                    seal.write_text(
                        json.dumps({"grades": dict.fromkeys(graded, "graded")})
                    )
                    with self.subTest(case=case), self.assertRaises(AssertionError):
                        release.other_branch_field_position(
                            case, "L-T", "K", {"event": "fixture"}
                        )

    def test_only_the_answer_seal_and_count_change_in_frozen_grader(self):
        verify_scoring_function()
        ids = run_ids()
        self.assertEqual(len(ids), 12)
        self.assertEqual({i.split("-")[1] for i in ids}, {"V01", "V02", "V03"})

    def test_excluded_unfinished_request_keeps_unknown_usage(self):
        base = {
            "phase": "validation",
            "remote_requests": 0,
            "remote_api_cost": 0,
            "start_utc": "2026-12-01T12:00:00+00:00",
        }
        completed = dict(
            base,
            id="qwen-V03-N-d01",
            usage={"prompt_tokens": 200, "completion_tokens": 40},
            response_sha256="a" * 64,
            end_utc="2026-12-01T12:00:10+00:00",
            seconds=10,
        )
        interrupted = dict(base, id="qwen-V04-F-d01")
        out = ledger([completed, interrupted])
        self.assertEqual(out["local"]["responses"], 1)
        self.assertEqual(out["local"]["known_generated_tokens"], 40)
        self.assertEqual(out["local"]["without_usage_receipt"], [interrupted["id"]])
        self.assertEqual(
            out["by_role_and_scope"]["selected_first_attempts"]["requests"], 1
        )
        self.assertEqual(
            out["by_role_and_scope"]["excluded_fourth_question"]["responses"], 0
        )


if __name__ == "__main__":
    unittest.main()
