"""Offline regressions for bounded semantic checks and the published three-case audit."""

import json
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports/qwen_capability_audit"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


class FieldTests(unittest.TestCase):
    def test_same_units_and_different_answers(self):
        from qwen_capability_audit import weight

        for spelling in ("8lb 11oz", "8 lbs 11 oz", "8 pounds, 11 ounces."):
            self.assertEqual(weight(spelling), (8, 11))
        self.assertNotEqual(weight("11 lbs 8 oz"), (8, 11))
        for ambiguous in (
            "8 or 9 lb 11 oz",
            "approx 8 lb 11 oz",
            "8 lb",
            "8.5 lb 11 oz",
            "8 kg 11 oz",
        ):
            self.assertIsNone(weight(ambiguous))

    def test_answer_fields_are_distinct_from_explanation(self):
        from qwen_capability_audit import answer_features

        example = 'Ada and Ida   Title:- "A Short Guide"'
        explanation = "Ida Doe and Ada Roe wrote A Short Guide."
        row = answer_features("V01", "Doe and Roe", explanation, example, [])
        self.assertFalse(row["field_matches"])
        self.assertTrue(row["answer_elements_in_explanation"])
        self.assertTrue(row["submitted_two_surnames_linked_in_explanation"])
        self.assertFalse(row["title_in_own_observations"])

    def test_no_answer_field_is_distinct_from_wrong_measurement(self):
        from qwen_capability_audit import answer_features

        row = answer_features(
            "V02",
            "Unable to determine from these two catalogue records",
            "",
            "8lb 11oz",
            [],
        )
        self.assertTrue(row["explicit_no_answer_in_field"])
        self.assertFalse(row["parsed_both_units"])
        self.assertFalse(row["field_matches"])


class PublishedAuditTests(unittest.TestCase):
    def test_public_artifacts_exclude_private_text(self):
        from fd2_upstream import evaluation

        local = ROOT / ".local/parallel_runs/fd9_qwen"
        if not local.is_dir():
            self.skipTest("Requires the private, closed FD9-Qwen archive")
        public_files = [p for p in OUT.iterdir() if p.is_file()]
        public_files += list((ROOT / "protocol/qwen_capability_audit").glob("*.json"))
        public_files += list((ROOT / "scripts").glob("qwen_audit*.py"))
        public_files += [ROOT / "scripts/qwen_capability_audit.py", Path(__file__)]
        public = "\n".join(
            p.read_text(encoding="utf8") for p in public_files
        ).casefold()
        for row in load(OUT / "grade_comparison.redacted.json"):
            k, case = row["run"], row["case"]
            grade = load(local / "scoring" / (k + ".verified.json"))
            final = load(local / "runs" / (k + ".json"))["final"]
            private = [
                load(local / "cases" / (case + ".input.json"))["question"],
                load(local / "scoring" / (case + ".gold.json"))["target"],
                evaluation("answer_extract").extract_exact_answer(final),
                final,
                load(local / "http" / (k + "-judge.response.json"))["choices"][0][
                    "message"
                ]["content"],
                *(w["quote"] for w in grade["witnesses"] if len(w["quote"]) >= 24),
            ]
            for value in private:
                self.assertFalse(
                    value.casefold() in public, "Private field present for " + k
                )

    def test_all_arms_and_only_one_grade_disagreement(self):
        rows = load(OUT / "grade_comparison.redacted.json")
        self.assertEqual(
            {(r["case"], r["arm"]) for r in rows},
            {(c, a) for c in ("V01", "V02", "V03") for a in ("N", "K", "F", "L-T")},
        )
        self.assertEqual(
            [r["run"] for r in rows if r["field_matches"] != r["archived_correct"]],
            ["qwen-V02-F"],
        )
        self.assertEqual(
            sum(r.get("explicit_no_answer_in_field", False) for r in rows), 2
        )
        self.assertEqual(sum(r["archived_explicit_abstention"] for r in rows), 0)

    def test_channel_and_wall_accounting(self):
        data = load(OUT / "timing.json")
        rows = load(OUT / "channel_counts.json")
        for key in ("actor", "answer_judge", "evidence_judge", "pair_review"):
            part = [r for r in rows if r["role"] == key]
            s = data["services"][key]
            self.assertEqual(sum(r["completion"] for r in part), s["completion_tokens"])
            self.assertEqual(
                sum(r["reasoning"] for r in part), s["reasoning_retokenized"]
            )
            self.assertEqual(
                s["completion_tokens"],
                sum(
                    s[k]
                    for k in (
                        "reasoning_retokenized",
                        "ordinary_retokenized",
                        "tool_names_args_retokenized",
                        "serialization_remainder_tokens",
                    )
                ),
            )
        decisions = load(OUT / "decisions.redacted.json")
        self.assertEqual(
            Counter(x["finish"] for x in decisions), {"stop": 12, "tool_calls": 20}
        )
        self.assertEqual(sum(x["returned_to_next_request"] for x in decisions), 20)
        self.assertAlmostEqual(
            data["actor_http_and_tools_union_s"] + data["remaining_inside_tasks_s"],
            data["actor_task_interval_union_s"],
            places=3,
        )
        self.assertEqual(data["model_tool_overlap_s"], 0)

    def test_engineering_coverage_and_cost(self):
        plan = load(ROOT / "protocol/qwen_capability_audit/mode_probe.json")
        m = load(OUT / "mode_results.json")
        rows = m["fresh"]
        self.assertEqual([[r["id"], r["mode"]] for r in rows], plan["sequence"])
        self.assertEqual(len({r["source_request_sha256"] for r in rows}), 6)
        self.assertEqual(len({r["request_sha256"] for r in rows}), 8)
        self.assertEqual(len(m["paired_controls"]), 2)
        for r in rows:
            self.assertEqual(r["reasoning_channel_nonempty"], r["mode"] == "on")
            self.assertEqual(r["cache_tokens"], 0)
        for k in ("completion_tokens", "input_tokens"):
            ledger_key = "prompt_tokens" if k == "input_tokens" else k
            self.assertEqual(sum(x[k] for x in rows), m["ledger"][ledger_key])
        self.assertEqual(m["ledger"]["new_actor_trajectories"], 0)
        self.assertEqual(m["ledger"]["executed_tool_calls"], 0)
        self.assertEqual(m["ledger"]["remote_model_requests"], 0)


if __name__ == "__main__":
    unittest.main()
