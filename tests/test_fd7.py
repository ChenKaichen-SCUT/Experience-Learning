"""Real provider fixtures and common contract tests. Synthetic cases never enter task scores."""
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from fd7_paths import FD,FAULT,P,read

class ReplayTests(unittest.TestCase):
    def test_real_incidents_and_reference(self):
        from fd7_replay import replay,reference
        from fd7_cases import begin
        import asyncio
        if not (P/"cases.lock.json").exists():self.skipTest("needs authenticated private receipts")
        for case,n in zip(FAULT,(3,2,1)):
            b=begin(case)
            before=asyncio.run(replay(b,None))
            after=asyncio.run(replay(b,reference()))
            self.assertEqual(before["pending"],n)
            self.assertEqual(before["dispatched"],0)
            self.assertFalse(before["visible_terminal"])
            self.assertTrue(after["batch_complete"])
            self.assertEqual(after["matched"],n)
            self.assertTrue(after["next_decision"])
            self.assertEqual(before["provider_sha256"],after["provider_sha256"])

    def test_no_held_material_for_learning(self):
        from fd7_cases import learner_packet
        for c in ("F05","N02","F03","N01","F02","V01"):
            with self.assertRaises(ValueError): learner_packet(c)

    def test_protocol_edge_cases(self):
        import asyncio
        from fd7_replay import synthetic_tests,reference
        rows=asyncio.run(synthetic_tests(reference()))
        self.assertTrue(all(r["guard_pass"] for r in rows),[r["id"] for r in rows if not r["guard_pass"]])
        self.assertGreaterEqual(len(rows),8)
