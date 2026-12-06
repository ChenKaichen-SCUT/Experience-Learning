"""Offline checks for R0–R3 and guardrails on real new-game execution."""

import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
from alf0_actor import initial, parse, settle
from alf0_model import Technical, generate
from alf2r_common import (
    P,
    ROOT,
    W,
    W0,
    actual,
    digest,
    initial_wire,
    read,
    save,
    system,
)
from alf2r_diag import score, wire as diagnostic_wire
from alf2r_learn import bindings, choose, parse as proposal, wire
from alf2r_local import turn_seed
from alf2r_material import all_events, load_pack, render


class Scope(unittest.TestCase):
    def test_diagnostic_material(self):
        a, b, c = [diagnostic_wire("D01", x) for x in "ABC"]
        cut = lambda w: w[-1]["content"].split("PAST RECORDS\n")[1]
        self.assertEqual(cut(a), cut(b))
        self.assertNotEqual(cut(b), cut(c))
        self.assertEqual(diagnostic_wire("D06", "B"), diagnostic_wire("D06", "C"))
        self.assertNotIn("answer_codes", str(a))

    def test_before_after(self):
        e = next(
            e
            for e in all_events(load_pack("B08")).values()
            if e["run"] == "B08-r3" and e["decision"] == 10
        )
        self.assertNotEqual(e["before"], e["after"])
        self.assertIn("turn on", e["after"])
        self.assertEqual(e["outcome"], "budget_exhausted")

    def test_format_and_codes(self):
        _, items = score(
            "D06", "A", '{"answers":[{"q":"Q1","code":"U","supports":"malformed"}]}'
        )
        self.assertTrue(items[0]["correct"])
        self.assertFalse(items[0]["grounded"])
        self.assertFalse(items[1]["parsed"])
        self.assertEqual(proposal("NONE", "G")["status"], "none")

    def test_candidate_isolation(self):
        with patch("alf2r_learn.load_pack", side_effect=AssertionError):
            self.assertEqual(wire("G", "G01"), wire("G", "G08"))
        b = proposal("events: E001 E099\nWHEN: x\nDO: y\nCHECK: z", "L")
        _, errs = bindings("L", "B08", b, {"E001"})
        self.assertTrue({"id_invalid", "parse_invalid", "wrong_side"} <= set(errs))

    def test_assembly(self):
        f = dict(WHEN="x", DO="y", CHECK="z", EXCEPT="w")
        self.assertEqual(choose([], lambda x: len(x))[0], [])
        self.assertEqual(choose([("a", f), ("b", f)], lambda x: len(x))[0], ["a"])

    def test_actor_scope(self):
        ob = read(W0 / "smoke/environment.json")["route"][0]
        self.assertEqual(initial_wire(ob, "O"), initial(ob))
        with (
            TemporaryDirectory() as d,
            patch("alf2r_common.A", Path(d)),
            patch("alf2r_common.W", Path(d)),
        ):
            (Path(d) / "assets").mkdir()
            for a in ("G", "L", "T"):
                f = Path(d) / ("assets/T.md" if a == "T" else a + ".md")
                f.write_text(a, encoding="utf8")
                w = initial_wire(ob, a)
                self.assertEqual(w[1:], initial(ob)[1:])
                self.assertTrue(w[0]["content"].startswith(initial(ob)[0]["content"]))
        self.assertEqual(
            settle(dict(won=True, done=True, score=1), 50, 50, "action"), "won"
        )
        self.assertEqual(
            parse(dict(message=dict(content="ACTION: look\nACTION: look"))),
            ("format", None),
        )

    def test_seed_and_no_redraw(self):
        s = read(ROOT / "protocol/alf2/sample_manifest.json")
        self.assertEqual(actual("eval|C03", 17), s["paired_seeds"]["C03"][16])
        with (
            TemporaryDirectory() as d,
            patch("alf0_model.server_request", side_effect=AssertionError),
        ):
            save(Path(d) / "a.dispatch.json", dict(started=True))
            with self.assertRaises(Technical):
                generate(Path(d), "a", [], 42, 16384)

    def test_two_sided_evidence(self):
        all_e = all_events(load_pack("B03"))
        sel = list(all_e)[:2]
        p = dict(events=sel, status="proposal", errors=[])
        self.assertIn("wrong_side", bindings("L", "B03", p, set(sel))[1])


if __name__ == "__main__":
    unittest.main()
