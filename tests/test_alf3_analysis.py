"""Synthetic post-freeze regression checks for the estimators and the independent scorer."""

import unittest
from alf3_stats import bootstrap, describe, limits
from alf3_object_audit import Ledger


class AnalysisChecks(unittest.TestCase):
    def game(self, c, k, f, o, t, s, st):
        return dict(
            case=c,
            kind=k,
            floor=f,
            O=o,
            T=t,
            S=s,
            ST=st,
            steps={a: 4 for a in ("O", "T", "S", "ST")},
        )

    def test_interaction_and_missing(self):
        games = [
            self.game("x", 1, "a", False, False, False, True),
            self.game("y", 1, "b", True, False, True, False),
        ]
        r = describe(games)
        self.assertEqual(r["contrasts"]["ST-S"]["rescues"], ["x"])
        self.assertEqual(r["contrasts"]["ST-S"]["regressions"], ["y"])
        self.assertEqual(r["contrasts"]["T-O"]["difference"], -0.5)
        self.assertEqual(r["contrasts"]["interaction"]["difference"], 0.5)
        games[0]["O"] = None
        r = describe(games)
        self.assertEqual(r["contrasts"]["interaction"]["joint_scored"], 1)
        self.assertEqual(limits(games[0], "interaction"), (1, 2))
        self.assertEqual(
            r["contrasts"]["interaction"]["bound_over_planned"], [0.5, 1.0]
        )

    def test_floor_weights(self):
        games = [
            self.game("x", 1, "a", False, False, False, True),
            self.game("y", 1, "a", False, False, False, True),
            self.game("z", 2, "b", False, False, True, False),
        ]
        r = describe(games)["contrasts"]["ST-S"]
        self.assertAlmostEqual(r["difference"], 1 / 3)
        self.assertEqual(r["equal_floor"], 0)
        x = bootstrap(games, 50)
        self.assertEqual(x, bootstrap(games, 50))
        self.assertEqual(x["within_family_games"]["ST-S"], [1 / 3, 1 / 3])

    def test_independent_object_relations(self):
        led = Ledger(
            {"observation": "synthetic room"}, 6, ("testwidget", "testbasket"), {}, {}
        )

        def add(obs, cmd):
            n = len(led.history) + 1
            return led.apply(
                dict(d=n, action="synthetic", event_file_sha256=str(n)),
                {"observation": obs, "won": False},
                cmd,
                "action",
            )

        for n in (1, 1, 2):
            o = f"testwidget {n}"
            src = "testbasket 1" if len(led.deliveries) == 1 else "testtable 1"
            add(f"You pick up the {o} from the {src}.", f"take {o} from {src}")
            add(f"You move the {o} to the testbasket 1.", f"move {o} to testbasket 1")
        self.assertTrue(led.confirmed_goal())
        self.assertEqual(led.history[-1]["max_same_receptacle"], 2)
        self.assertEqual(
            sum("same_instance_redelivery" in r["events"] for r in led.history), 1
        )
        r = add(
            "You pick up the testwidget 2 from the testbasket 1.",
            "take testwidget 2 from testbasket 1",
        )
        self.assertIn("pickup_after_delivery", r["events"])
        self.assertFalse(led.confirmed_goal())

    def test_independent_alternate_order(self):
        ledger = Ledger(
            {"observation": "synthetic room"}, 2, ("testcoin", "testlamp"), {}, {}
        )
        for idx, (obs, cmd) in enumerate(
            [
                (
                    "You arrive at testtable 1. On the testtable 1, you see a testlamp 1.",
                    "go to testtable 1",
                ),
                ("You turn on the testlamp 1.", "use testlamp 1"),
                ("You arrive at testbox 1.", "go to testbox 1"),
                (
                    "You pick up the testcoin 1 from the testbox 1.",
                    "take testcoin 1 from testbox 1",
                ),
                ("You arrive at testtable 1.", "go to testtable 1"),
            ],
            1,
        ):
            o = ledger.apply(
                dict(d=idx, action="synthetic", event_file_sha256=str(idx)),
                {"observation": obs, "won": idx == 5},
                cmd,
                "action",
            )
        self.assertIn("ordinary_goal_satisfied", o["events"])
