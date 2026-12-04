"""Real provider fixtures and common contract tests. Synthetic cases never enter task scores."""

import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from fd7_paths import FD, FAULT, P, read


class ReplayTests(unittest.TestCase):
    def test_real_incidents_and_reference(self):
        from fd7_replay import replay, reference
        from fd7_cases import begin
        import asyncio

        if not (P / "cases.lock.json").exists():
            self.skipTest("needs authenticated private receipts")
        for case, n in zip(FAULT, (3, 2, 1)):
            b = begin(case)
            before = asyncio.run(replay(b, None))
            after = asyncio.run(replay(b, reference()))
            self.assertEqual(before["pending"], n)
            self.assertEqual(before["dispatched"], 0)
            self.assertFalse(before["visible_terminal"])
            self.assertTrue(after["batch_complete"])
            self.assertEqual(after["matched"], n)
            self.assertTrue(after["next_decision"])
            self.assertEqual(before["provider_sha256"], after["provider_sha256"])

    def test_no_held_material_for_learning(self):
        from fd7_cases import learner_packet

        for c in ("F05", "N02", "F03", "N01", "F02", "V01"):
            with self.assertRaises(ValueError):
                learner_packet(c)

    def test_protocol_edge_cases(self):
        import asyncio
        from fd7_replay import synthetic_tests, reference

        rows = asyncio.run(synthetic_tests(reference()))
        self.assertTrue(
            all(r["guard_pass"] for r in rows),
            [r["id"] for r in rows if not r["guard_pass"]],
        )
        self.assertGreaterEqual(len(rows), 8)

    def test_authentic_call_identity_and_budgets(self):
        import asyncio
        from fd7_cases import begin, sixth_boundary, historical_boundary
        from fd7_replay import replay, reference

        for case in FAULT:
            old = sixth_boundary(case) if case == "N02" else historical_boundary(case)
            current = begin(case)
            self.assertEqual(current, old)
            actual = asyncio.run(replay(current, reference()))
            self.assertEqual(
                [c["id"] for c in actual["expected"]],
                [d["id"] for d in actual["replies"]],
            )
            self.assertEqual(
                len(actual["dispatcher"]),
                len(set(c["id"] for c in actual["dispatcher"])),
            )
            self.assertLessEqual(actual["prior_operations"] + actual["dispatched"], 50)
        self.assertIn(
            "run_python", [s["function"]["name"] for s in begin("N02")["schemas"]]
        )

    def test_real_ordinary_guards_remain_ordinary(self):
        from fd7_replay import normal_ok

        r = read(FD / "replays/calibration.json")
        truth = {i["id"]: i for i in r if i["arm"] == "O"}
        self.assertEqual(
            len(
                {
                    i["response_file_sha256"]
                    for i in read(P / "cases.lock.json")["guards"]
                }
            ),
            10,
        )
        for x in r:
            if x["id"].startswith(("G", "J")):
                self.assertTrue(normal_ok(x))
                self.assertEqual(
                    x["visible_terminal"], truth[x["id"]]["visible_terminal"]
                )
                self.assertEqual(
                    x["provider_sha256"], truth[x["id"]]["provider_sha256"]
                )

    def test_task_document_capability(self):
        from fd6_sandbox import execute

        read_seen = (
            "def run(args,get_seen_document):\n    return get_seen_document(args['id'])"
        )
        allow = execute(
            read_seen, {"id": "visible"}, {"visible"}, {"visible": "sample body"}.get
        )
        deny = execute(
            read_seen,
            {"id": "elsewhere"},
            {"visible"},
            {"elsewhere": "unseen body"}.get,
        )
        self.assertEqual(allow["result"], "sample body")
        self.assertFalse(deny["accesses"][0]["allowed"])
        self.assertNotIn("unseen body", str(deny))
        fixture = read(FD / "system/sandbox.json")
        self.assertFalse(fixture["platform"]["external_route"])
        self.assertTrue(fixture["platform"]["root_read_only"])

    def test_common_permissions_and_no_reference_in_packets(self):
        import json
        from fd7_cases import learner_packet
        from fd7_learn import common_messages
        from fd7_replay import reference

        for case in ("F04", "T07"):
            packet = learner_packet(case)
            self.assertNotIn("target", packet)
            for ev in packet["trajectory"]:
                self.assertNotIn("reasoning_content", ev["assistant"])
            originals = []
            for arm in ("B", "D", "R"):
                msg = common_messages(case, arm)
                self.assertNotIn(reference()["code"], msg[1]["content"])
                originals.append(json.loads(msg[1]["content"]))
            self.assertEqual(originals[0], originals[1])
            self.assertEqual(originals[1], originals[2])
            self.assertEqual(
                originals[0]["permissions"],
                ["experience", "tool", "workflow", "no_change"],
            )

    def test_confirmed_usage_and_actor_identity(self):
        from fd7_control import rows

        env = read(FD / "system/format.json")
        for r in rows():
            if r["status"] == "ok":
                u = r["usage"]
                self.assertEqual(
                    u["prompt_tokens"] + u["completion_tokens"], u["total_tokens"]
                )
                self.assertEqual(r["fingerprint"], env["fingerprint"])

    def test_pretest_prediction_and_final_freeze(self):
        if not (FD / "system/first_answers.json").is_file():
            self.skipTest("phase still running")
        from fd7_integrity import isolation
        from fd7_control import rows

        s = isolation(rows())
        self.assertEqual(s["cold_sessions"], 12)
        self.assertGreaterEqual(s["pretest_then_observation"], 12)
        self.assertEqual(s["learner_contexts"], 3 * s["pretest_then_observation"])
