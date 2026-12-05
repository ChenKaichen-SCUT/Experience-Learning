"""The FD9 funding wait cannot resubmit an ambiguous or individually unaffordable request."""

import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from fd9_admission import PRE_DISPATCH, WaitForSettlement


class Admission(unittest.TestCase):
    def test_wait_preserves_body_and_only_one_send_per_id(self):
        first = Event()
        denied = Event()
        release = Event()
        actual = []
        tried = []
        state = [True]
        body = {
            "messages": [{"role": "user", "content": "fixture"}],
            "max_tokens": 393216,
        }

        def send(control, ident, kind, payload, meta):
            self.assertIs(payload, body)
            tried.append(ident)
            if ident == "a":
                first.set()
                release.wait(5)
                state[0] = False
            elif state[0]:
                denied.set()
                raise RuntimeError(PRE_DISPATCH)
            actual.append(ident)
            return ident

        wrapped = WaitForSettlement(send, lambda c, i, b: "competing")
        with ThreadPoolExecutor(2) as pool:
            a = pool.submit(wrapped, None, "a", "actor", body, {})
            self.assertTrue(first.wait(2))
            b = pool.submit(wrapped, None, "b", "actor", body, {})
            self.assertTrue(denied.wait(2))
            release.set()
            self.assertEqual([a.result(3), b.result(3)], ["a", "b"])
        self.assertEqual(actual, ["a", "b"])
        self.assertEqual(tried.count("b"), 2)

    def test_unaffordable_single_and_ambiguous_never_reenter_sender(self):
        for message, state in [
            (PRE_DISPATCH, "single_unavailable"),
            ("Unsettled provider response", "room"),
        ]:
            calls = []

            def send(*a, calls=calls, message=message):
                calls.append(1)
                raise RuntimeError(message)

            wrapper = WaitForSettlement(send, lambda *a, state=state: state)
            with self.assertRaises(RuntimeError):
                wrapper(None, "x", "actor", {}, {})
            self.assertEqual(calls, [1])

    def test_dispatched_artifact_aborts_pre_reservation_reentry(self):
        calls = []

        def send(*a):
            calls.append(1)
            raise RuntimeError(PRE_DISPATCH)

        def inspect(*a):
            raise RuntimeError("artifact exists")

        with self.assertRaisesRegex(RuntimeError, "artifact exists"):
            WaitForSettlement(send, inspect)(None, "x", "actor", {}, {})
        self.assertEqual(calls, [1])


if __name__ == "__main__":
    unittest.main()
