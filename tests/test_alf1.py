"""Admission tests use archived smoke controls and synthetic scheduler boundary fixtures."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from alf0_actor import advance, initial, parse, settle
from alf0_model import Technical
from alf1_common import (
    CASES,
    MENU_TEXT,
    OLD,
    P,
    R,
    ROOT,
    W,
    Worker,
    aggregate_gate,
    digest,
    filehash,
    read,
    run_seed,
    save,
    schedule,
    slot,
    visible,
)
from alf1_gates import menu_eligible, prefix_candidate, select_menu
from alf1_prepare import choose
from alf1_run import act
from test_alf0 import Admission as OriginalAdmission


class Study(unittest.TestCase):
    def test_independence_selection_seeds(self):
        old = read(OLD / "selected/selected.json")
        cat = read(W / "prep/catalog.json")
        selected, _ = choose(cat["eligible"], old)
        self.assertEqual(selected, choose(list(reversed(cat["eligible"])), old)[0])
        self.assertEqual(selected, read(W / "selected/selected.json"))
        self.assertEqual(set(selected), set(CASES))
        self.assertEqual(len({v["game_sha256"] for v in selected.values()}), 30)
        self.assertFalse(
            {v["path"] for v in selected.values()} & {v["path"] for v in old.values()}
        )
        self.assertEqual(len(set(schedule())), 120)
        self.assertEqual(
            len(
                {
                    run_seed(slot(s)["namespace"], d)["actual"]
                    for s in schedule()
                    for d in range(1, 51)
                }
            ),
            6000,
        )
        self.assertNotEqual(W, OLD)
        self.assertEqual(
            filehash(P / "prompt.txt"), filehash(ROOT / "protocol/alf0/prompt.txt")
        )

    def test_gate_boundaries_and_unknown(self):
        rs = [
            dict(case=c, status=t)
            for c in [*CASES[:5], CASES[5]]
            for t in ("won", "budget_exhausted")
        ]
        self.assertEqual(aggregate_gate(rs)["decision"], "closed")
        self.assertEqual(aggregate_gate(rs[:-2])["decision"], "open")
        self.assertEqual(aggregate_gate(rs, True)["decision"], "pause")
        rs[-1]["status"] = "technical_unknown"
        self.assertEqual(aggregate_gate(rs)["decision"], "open")

    def test_menu_selection(self):
        self.assertTrue(menu_eligible(25, 10))
        self.assertFalse(menu_eligible(26, 10))
        self.assertFalse(menu_eligible(10, 9))

        def row(c, status, rep=1):
            return dict(
                case=c,
                status=status,
                run=f"{c}-r{rep}",
                repeat=rep,
                steps=50,
                rejected=25,
            )

        rows = [row(c, "budget_exhausted") for c in ("B01", "B02", "B06", "B11")]
        self.assertEqual(select_menu(rows)["decision"], "no_success_control")
        rows.extend([row("B07", "won"), row("B01", "budget_exhausted", 2)])
        g = select_menu(rows)
        self.assertEqual(g["failure_games"], ["B01", "B06", "B11"])
        self.assertEqual(g["control"], "B07")
        self.assertEqual(g["eligible"]["B01"], ["B01-r1", "B01-r2"])
        self.assertEqual(select_menu(rows[:2])["decision"], "closed")

    def test_menu_is_temporal_and_private(self):
        states = read(OLD / "smoke/environment.json")["route"]
        wire = initial(states[0])
        self.assertIs(visible(wire, states[0], "Free"), wire)
        extra = visible(wire, states[0], "Menu")
        self.assertEqual(
            extra[-1]["content"],
            wire[-1]["content"]
            + "\n\n"
            + MENU_TEXT
            + "\n"
            + "\n".join(states[0]["admissible"]),
        )
        continued = advance(wire, "ACTION: look", "action", states[1])
        again = visible(continued, states[1], "Menu")
        self.assertEqual(again[:-1], continued[:-1])
        self.assertNotIn(MENU_TEXT, str(continued))
        self.assertEqual(visible(continued, states[1], "A"), continued)

    def test_prefix_checks_visible_history_and_opportunity(self):
        ss = read(OLD / "smoke/environment.json")
        ob = ss["route"][0]

        def ev(cmd, out, listed):
            return dict(
                command=cmd,
                raw="ACTION: " + cmd,
                kind="action",
                decision=1,
                steps=1,
                prefix_sha256=digest(initial(ob)),
                before_sha256=digest(ob),
                admissible_before=listed,
                after=out,
            )

        win = ev(ss["commands"][0], ss["route"][1], True)
        fail = ev("go to unknown 999", ss["negative"][1], False)
        with (
            patch("alf1_gates.read", return_value=ob),
            patch("alf1_gates.target_name", return_value="book"),
        ):
            with patch("alf1_gates.events", side_effect=[[win], [fail]]):
                g = prefix_candidate("B01", "success", "failure")
                self.assertEqual((g["decision"], g["prior_steps"]), (1, 0))
            with patch(
                "alf1_gates.events",
                side_effect=[[win], [{**fail, "prefix_sha256": "other"}]],
            ):
                self.assertIsNone(prefix_candidate("B01", "success", "failure"))

    def test_step_marker_and_budgets(self):
        ob = read(OLD / "smoke/environment.json")["route"][0]
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            save(d / "d001.send.json", {"test": True})
            with self.assertRaisesRegex(Technical, "uncertain_environment_step"):
                act(None, d, "d001", "action", "look", ob)
            self.assertEqual(act(None, d, "d002", "format", None, ob), (ob, 0))
        self.assertEqual(settle(ob, 50, 49, "action"), "budget_exhausted")
        w = Worker("test-isolation")
        self.assertEqual(w.args[w.args.index("--network") + 1], "none")
        mount = w.args[w.args.index("--mount") + 1]
        self.assertIn(str(W / "selected"), mount)
        self.assertNotIn(str(OLD / "selected"), mount)
        self.assertEqual(
            parse({"message": {"content": "ACTION: go to wrong 7"}}),
            ("action", "go to wrong 7"),
        )


if __name__ == "__main__":
    suites = [
        unittest.defaultTestLoader.loadTestsFromTestCase(t)
        for t in (OriginalAdmission, Study)
    ]
    names = [test.id().split(".")[-1] for suite in suites for test in suite]
    result = unittest.TextTestRunner(verbosity=1).run(unittest.TestSuite(suites))
    if not result.wasSuccessful():
        sys.exit(1)
    save(
        R / "engineering_checks.json",
        dict(
            passed=True,
            tests=names,
            local_generations=0,
            smoke_container_scratch="An initial multi-game sample-reset worker filled its fixed tmpfs after 11 resets. Selection was unchanged; each expected initial state was rechecked in a fresh worker before freeze.",
        ),
    )
