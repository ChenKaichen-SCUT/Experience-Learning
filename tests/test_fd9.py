"""Regression contracts for the source/validation boundary and outcome-blind choices."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import fd9_common as c
from fd9_score import choose, reserve, source_range


class Protocol(unittest.TestCase):
    def test_withheld_inputs_are_guarded_even_when_present(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(c, "FD", Path(d)),
            patch.object(c, "P", Path(d)),
        ):
            (Path(d) / "cases").mkdir()
            (Path(d) / "scoring").mkdir()
            (Path(d) / "cases/V01.input.json").write_text('{"question":"private"}')
            (Path(d) / "scoring/V01.gold.json").write_text('{"target":"private"}')
            with self.assertRaises(FileNotFoundError):
                c.question("V01")
            with self.assertRaises(FileNotFoundError):
                c.gold("V01")
            with self.assertRaises(FileNotFoundError):
                c.gold("S01")

    def test_reserve_either_trigger_and_boundary(self):
        def row(w, s):
            return {"wrong": w, "supported_correct": s}

        six = [row(1, 1)] * 6
        self.assertFalse(reserve(six + [row(1, 0)] * 2))
        self.assertTrue(reserve(six + [row(1, 0)]))
        self.assertTrue(reserve(six[:5] + [row(3, 0)] * 3))
        self.assertTrue(reserve([row(0, 3)] * 24))

    def test_comparison_prefers_grounding_then_operations(self):
        runs = [
            {"run": "x" + str(i), "rep": str(i), "operations": 2 - i, "turns": 1}
            for i in range(3)
        ]
        grade = [
            {"run": r["run"], "correct": v, "field": f, "relations": k}
            for r, v, f, k in zip(
                runs,
                [True, True, False],
                ["supported"] * 3,
                ["complete", "partial", "partial"],
            )
        ]
        self.assertEqual(choose(runs, grade), (runs[0], [runs[2]]))
        grade[0]["field"] = "uncertain"
        self.assertEqual(choose(runs, grade), (runs[1], [runs[2]]))
        grade[1]["correct"] = None
        self.assertEqual(choose(runs, grade), (None, []))

    def test_exact_source_alignment(self):
        self.assertEqual(source_range("A\n B", "A B"), [0, 4])
        self.assertIsNone(source_range("seen", "absent"))

    def test_public_slots_are_unique_and_prior_exclusions_respected(self):
        m = c.manifest()
        cases = m["cases"]
        self.assertEqual(
            [
                sum(r["cohort"] == s for r in cases)
                for s in ("source-core", "source-reserve", "validation")
            ],
            [24, 6, m["validation_planned"]],
        )
        ids = [r["qid_sha256"] for r in cases]
        self.assertFalse(
            set(ids).intersection(
                c.read(c.P / "exposure_audit.json")["excluded_sha256"]
            )
        )
        self.assertEqual(len(ids), len(set(ids)))
        names = [r["case"] + "-" + a for r in cases for a in r["order"]]
        self.assertEqual(len(names), len(set(names)))
        for r in cases:
            self.assertLess(r["max_previous_similarity"], 0.85)
            self.assertEqual(
                set(r["order"]),
                set(c.ARMS if r["split"] == "validation" else ["r1", "r2", "r3"]),
            )

    def test_native_stages_and_curator_do_not_modify_preambles(self):
        c.upstream()
        from dataclasses import asdict

        from search_ttl.curator.react_staged import _Conserv, _Ledger
        from search_ttl.experience.staged_playbook import STAGES, StagedPlaybook

        empty = StagedPlaybook.from_omegaconf(None)
        self.assertEqual(empty.render(), (c.A / "K.md").read_text(encoding="utf8"))
        self.assertEqual(
            sum(
                s.bullet_count
                for s in StagedPlaybook.from_text(empty.render()).list_sections()
            ),
            0,
        )
        conf = c.read(c.P / "config.redacted.json")["curator_yaml"]
        ledger = _Ledger(empty, _Conserv(**conf["conservativeness"]), 1)
        ledger.add("FIND", "Synthetic test record.", ["synthetic"])
        self.assertEqual(asdict(ledger.ops[0])["source_reflection_ids"], ["synthetic"])
        for stage in STAGES.values():
            for line in stage["desc"]:
                self.assertIn(line, ledger.experience.render())
        self.assertEqual(
            sum(
                x.bullet_count
                for x in StagedPlaybook.from_text(
                    ledger.experience.render()
                ).list_sections()
            ),
            1,
        )
        self.assertEqual(
            ledger.ops[0].bullet_id_after,
            ledger.experience.read_section("FIND")[0].bullet_id,
        )

    def test_separate_reader_and_assets(self):
        c.upstream()
        from fd4_tools import READ
        from fd5_http import search_schema

        conf = c.read(c.P / "config.redacted.json")
        self.assertEqual(c.digest([search_schema(), READ]), conf["schema_sha256"])
        from search_ttl.agent.prompts import render_system_prompt

        self.assertEqual(render_system_prompt(None), render_system_prompt(""))
        self.assertEqual(
            c.sha(render_system_prompt(c.manual("K")).encode()),
            conf["system_sha256"]["K"],
        )
        self.assertNotEqual(conf["system_sha256"]["K"], conf["system_sha256"]["F"])


if __name__ == "__main__":
    unittest.main()
