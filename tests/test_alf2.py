"""Offline checks for custody, treatment, source evidence and recovery counting."""

import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from collections import Counter
from alf0_actor import initial, parse, settle
from alf0_model import Technical, generate
from alf2_common import (
    ARMS,
    CASES,
    GUARDS,
    MIX,
    P,
    W,
    W0,
    Worker,
    actual,
    digest,
    initial_wire,
    queue,
    read,
    save,
)
from alf2_learn import FIELDS, merged, messages, packet, unpack
from alf2_recovery import checkpoints, probe_choices


class Admission(unittest.TestCase):
    def test_treatment(self):
        ob = read(W0 / "smoke/environment.json")["route"][0]
        self.assertEqual(initial(ob), initial_wire(ob, "O"))
        with TemporaryDirectory() as d, patch("alf2_common.A", Path(d)):
            for a in ("L", "G"):
                (Path(d) / (a + ".md")).write_text(a, encoding="utf8")
            for a in ("G", "L"):
                wire = initial_wire(ob, a)
                self.assertEqual(wire[1:], initial(ob)[1:])
                self.assertEqual(
                    wire[0]["content"],
                    initial(ob)[0]["content"]
                    + "\n\nAdditional task guidance (apply only when its conditions hold):\n"
                    + a,
                )

    def test_budget(self):
        self.assertEqual(
            settle(dict(won=True, done=True, score=1), 50, 50, "action"), "won"
        )
        self.assertEqual(
            settle(dict(won=False, done=False), 50, 49, "format"), "budget_exhausted"
        )
        self.assertEqual(
            settle(dict(won=False, done=False), 1, 0, "stop"), "agent_stop"
        )
        self.assertEqual(
            parse(dict(message=dict(content="ACTION: look\nACTION: look"))),
            ("format", None),
        )

    def test_seeds_and_rotation(self):
        q = queue()
        self.assertEqual(len({s["run"] for s in q}), 72)
        self.assertEqual(Counter(s["arm"] for s in q[::3]), dict(O=8, G=8, L=8))
        vals = [actual("eval|" + c, i)["actual"] for c in CASES for i in range(1, 51)]
        self.assertEqual(len(set(vals)), 1200)
        self.assertFalse(
            set(vals)
            & {actual("probe|" + c, i)["actual"] for c in CASES for i in range(1, 51)}
        )

    def test_no_resend(self):
        with (
            TemporaryDirectory() as d,
            patch("alf0_model.server_request", side_effect=AssertionError),
        ):
            save(Path(d) / "x.dispatch.json", {"started": True})
            with self.assertRaisesRegex(Technical, "uncertain_model_dispatch"):
                generate(Path(d), "x", [], 5, 16384)

    def test_source_isolation(self):
        with patch("alf2_learn.packet", side_effect=AssertionError):
            self.assertEqual(messages("G", "G01"), messages("G", "G08"))
        self.assertEqual(len(MIX), 8)
        self.assertEqual(len(GUARDS), 5)
        for c in (*MIX, *GUARDS):
            for p in packet(c):
                for e in p["timeline"]:
                    self.assertTrue(
                        set(e) <= set(["id", "actor", "feedback", "observation"])
                    )
        self.assertEqual(read(P / "exposure_audit.json")["overlapping_floors"], [])
        self.assertIn("none", Worker("test").args)

    def test_provenance(self):
        self.assertEqual(merged(unpack('{"rules":[]}'), set()), "")
        r = {k: "text" for k in FIELDS}
        r["source_ids"] = ["bogus"]
        with self.assertRaises(ValueError):
            merged({"rules": [r]}, set())

    def test_checkpoints(self):
        def event(d, look=False):
            return dict(
                run="test",
                case="case",
                d=d,
                action="look" if look else "attempt",
                kind="action",
                listed=look,
                nothing=not look,
                dispatched=True,
                command_sha256="x" if look else "y",
                response_observation_sha256=str(look),
                new_arrival=False,
                newly_named_entities=0,
                target_mentioned=False,
                target_pickup_newly_listed=False,
                goal_events=[],
                event_file_sha256=str(d),
                won=False,
                observable_same=True,
                legal_travel_options=1,
            )

        x = checkpoints([event(i, i > 4) for i in range(1, 8)])
        self.assertEqual(
            [(v["at"], v["end"], v["censored"]) for v in x if v["type"] == "R3"],
            [(3, 4, False)],
        )
        self.assertEqual(
            [(v["at"], v["strong"], v["censored"]) for v in x if v["type"] == "S3"],
            [(7, True, True)],
        )
        self.assertEqual(len([v for v in x if v["type"] == "R1"]), 4)
        self.assertEqual(probe_choices([], {}, {}), [])


if __name__ == "__main__":
    unittest.main()
