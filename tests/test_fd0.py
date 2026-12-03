import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from common import canonical
from normalize import (
    assess,
    field_id,
    label,
    make_split,
    normalize_file,
    reason_status,
    resolve,
    sample_strata,
)
from pairs import family_matrix, pair_counts
from verify_release import phrases, release_hashes, scan_public


class NormalizationTests(unittest.TestCase):
    def test_identity_and_unknown(self):
        self.assertEqual(field_id("001"), "001")
        self.assertIsNone(field_id(None))
        self.assertIsNone(field_id(True))
        self.assertEqual(label({"abbreviation": "ZZ"}), "ZZ")
        for raw in (
            {},
            {"abbreviation": None},
            {"abbreviation": "ERROR", "error": "classifier failure"},
        ):
            self.assertEqual(label(raw), "UNKNOWN")
        self.assertEqual(reason_status({}), "absent_field")
        self.assertEqual(reason_status({"reason": " "}), "empty")
        self.assertEqual(
            reason_status({"reason": "SR", "abbreviation": "SR"}), "placeholder"
        )

    def test_duplicate_conflict_and_known_failure(self):
        rows = [
            dict(query_id="001", abbreviation="SR", row_sha256="a"),
            dict(query_id="001", abbreviation="SR", row_sha256="a"),
            dict(query_id="001", abbreviation="PC", row_sha256="b"),
            dict(query_id="002", abbreviation="UNKNOWN", row_sha256="c"),
        ]
        unique, copies, conflicts = resolve(rows, ["query_id"])
        self.assertEqual((len(unique), copies, conflicts), (2, 1, 1))
        self.assertEqual(set(unique.values()), {"UNKNOWN"})
        self.assertEqual(
            pair_counts({"001": "UNKNOWN"}, {}, {"001", "002"}, True)["fixed"], 1
        )

    def test_multi_level_experience_denominator_and_summary(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            src = root / "details.json"
            groups = {
                key: [
                    {
                        "id": "same",
                        "level": i,
                        "abbreviation": fam,
                        "title": "synthetic",
                        "error": None,
                        "reason": "synthetic rationale",
                    }
                ]
                for key, i, fam in (("e1", 1, "SR"), ("e2", 2, "PC"))
            }
            src.write_text(json.dumps(groups))
            (root / "summary.json").write_text(
                json.dumps({"n_total": 2, "counts": {"SR": 1, "PC": 1}})
            )
            with patch("normalize.ART", root):
                rows, units, info = normalize_file(src, "experience", "hiexp", "test")
            self.assertEqual(len(rows), 2)
            self.assertEqual(units, {("e1", "same"): "SR", ("e2", "same"): "PC"})
            self.assertTrue(info["summary_matches"])
            self.assertEqual(sum(f == "SR" for f in units.values()) / len(units), 0.5)
            self.assertEqual(rows[0]["source_row"], "/e1/0")

    def test_official_split_stable_and_disjoint(self):
        ids = [f"{i:04d}" for i in range(830)]
        s = make_split(ids)
        self.assertEqual(s, make_split(ids[::-1]))
        self.assertEqual(
            [len(s[k]) for k in ("learn", "validation", "evaluation")], [100, 100, 630]
        )
        self.assertEqual(len(set().union(*s.values())), 830)
        with self.assertRaises(ValueError):
            make_split(ids[:-1] + [ids[0]])


class PairTests(unittest.TestCase):
    def test_four_cells_net_and_class_switch(self):
        u = {"01", "02", "03", "04", "05"}
        a = {"01": "SR", "02": "UNKNOWN", "03": "PC"}
        b = {"02": "EG", "03": "PC", "04": "EM"}
        p = pair_counts(a, b, u, True)
        self.assertEqual(
            [p[k] for k in ("fixed", "regressed", "both_wrong", "both_correct")],
            [1, 1, 2, 1],
        )
        self.assertEqual(p["fixed"] - p["regressed"], len(a) - len(b))
        matrix = family_matrix(a, b, u, True)
        self.assertEqual(
            (matrix["UNKNOWN", "EG"], matrix["CORRECT", "EM"], sum(matrix.values())),
            (1, 1, 5),
        )
        self.assertEqual(p["changed_family"], 1)

    def test_partial_outcome_is_not_success(self):
        a = {"01": "SR"}
        b = {"02": "UNKNOWN"}
        for u in (None, {"01", "02", "03"}):
            p = pair_counts(a, b, u, False)
            self.assertEqual(p["baseline_only"], 1)
            self.assertIsNone(p["both_correct"])
            self.assertIsNone(p["fixed"])
            self.assertNotIn(("CORRECT", "UNKNOWN"), family_matrix(a, b, u, False))
        with self.assertRaises(ValueError):
            pair_counts(a, b, {"01"}, True)

    def test_publication_gap_blocks_complement(self):
        cfg = {("m", "vanilla"): {"a": "SR"}, ("m", "ace"): {"a": "SR"}}
        info = dict(
            summary_matches=True,
            invalid_id_rows=0,
            conflicting_units=0,
            units=1,
            rollout_indices={"0": 1},
        )
        paper = {
            "table1": {"m": [50.0, 49.0]},
            "figure1_correct": {"m": [1, 1]},
            "figure3b_fixed_regressed_vs_vanilla": {"m": {"ace": [0, 0]}},
        }
        self.assertTrue(
            assess("m", "vanilla", cfg, info, {"a", "b"}, paper)["complement_verified"]
        )
        self.assertFalse(
            assess("m", "ace", cfg, info, {"a", "b"}, paper)["complement_verified"]
        )
        # Missing model/method is absent from the map, never a zero-failure configuration.
        self.assertNotIn(("m9", "finder"), cfg)
        cfg[("m2", "vanilla")] = {"a": "EM"}
        self.assertEqual(cfg["m", "vanilla"]["a"], "SR")

    def test_deterministic_primary_and_supplement(self):
        vals = {str(x): "SR" for x in range(20)}
        extra = [("supplement/alternative", list(vals), 3)]
        a = sample_strata(vals, "deepseek", ["SR"], extra)
        b = sample_strata(dict(reversed(list(vals.items()))), "deepseek", ["SR"], extra)
        self.assertEqual(a, b)
        self.assertEqual(
            [
                sum(t == s for t, q in a)
                for s in ("primary/SR", "supplement/alternative")
            ],
            [10, 3],
        )
        self.assertEqual(len(set(q for s, q in a)), 13)


class ReleaseTests(unittest.TestCase):
    def test_privacy(self):
        path = "reports/fd0/summary.md"
        raw = "this synthetic benchmark record contains a deliberately long fake protected passage for testing"
        for bad_path, data in [
            ("api.txt", b"dummy"),
            (".local/answers.json", b"dummy"),
            (path, ("sk-" + "x" * 26).encode()),
            (path, raw.encode()),
            (path, canonical(dict(query_id="0004"))),
        ]:
            with self.assertRaises(ValueError):
                scan_public(bad_path, data, set(phrases(raw)))
        scan_public(path, "只发布合计。".encode(), set(phrases(raw)))

    def test_deterministic_aggregation_and_hash(self):
        a = {"a": "SR", "b": "IP"}
        b = {"b": "SR", "c": "EM"}
        u = set("abcd")

        def fingerprint(a, b):
            matrix = family_matrix(a, b, u, True)
            rows = [[*k, matrix[k]] for k in sorted(matrix)]
            return release_hashes(
                {"counts.json": canonical([pair_counts(a, b, u, True), rows])}
            )

        self.assertEqual(
            fingerprint(a, b), fingerprint(dict(reversed(list(a.items()))), b)
        )


class ReleasedDataTests(unittest.TestCase):
    def test_released_pairs_and_fourth_model(self):
        import csv

        from common import ART, REPORT, read

        if (
            not (ART / "README.md").exists()
            or not (REPORT / "transitions.csv").exists()
        ):
            self.skipTest(
                "Run download_public.py and analyze.py for the release integration check"
            )
        with (REPORT / "transitions.csv").open(encoding="utf8") as f:
            pairs = list(csv.DictReader(f))
        self.assertEqual(len(pairs), 9)
        self.assertNotIn("qwen35_9b", {row["model"] for row in pairs})
        for row in pairs:

            def failed(method):
                path = (
                    ART
                    / "taxonomy"
                    / "BCP_trajectory_failure"
                    / method
                    / row["model"]
                    / "details.json"
                )
                return {str(x["query_id"]) for x in read(path)}

            old, new = failed(row["baseline"]), failed("finder")
            self.assertEqual(int(row["joint_failure"]), len(old & new))
            self.assertEqual(int(row["baseline_only"]), len(old - new))
            self.assertEqual(int(row["finder_only"]), len(new - old))
            if row["pair_status"] == "verified":
                self.assertEqual(int(row["both_correct"]), 630 - len(old | new))
            else:
                self.assertEqual(row["both_correct"], "")


if __name__ == "__main__":
    unittest.main()
