"""Admission regressions using official smoke receipts. Never generates model tokens."""

import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import alf0_model as model
from alf0_actor import FORMAT, advance, initial, parse, settle
from alf0_common import R, W, encode, filehash, read, save, sha, update
from alf0_env import Worker


def choice(text, **k):
    return {"finish_reason": "stop", "message": {"content": text, **k}}


class Admission(unittest.TestCase):
    def test_reset_identity(self):
        d = read(R / "environment_checks.json")
        self.assertTrue(d["identical_reset"])
        self.assertTrue(d["expert_free_replay_all_steps"])

    def test_won_vs_done(self):
        d = read(W / "smoke/environment.json")
        self.assertEqual(
            settle(d["negative"][-1], 50, 50, "action"), "budget_exhausted"
        )
        self.assertTrue(d["negative"][-1]["done"])
        self.assertFalse(d["negative"][-1]["won"])
        self.assertIsNone(settle(d["route"][0], 1, 0, "format"))

    def test_win_on_last_step(self):
        d = read(W / "smoke/environment.json")
        self.assertEqual(settle(d["route"][-1], 50, 50, "action"), "won")
        self.assertEqual(settle(d["route"][0], 1, 0, "stop"), "agent_stop")
        self.assertEqual(parse(choice("STOP")), ("stop", None))

    def test_invalid_format_budget(self):
        d = read(W / "smoke/environment.json")["route"][0]
        for x in (
            "",
            "look",
            "ACTION: look\nACTION: inventory",
            "ACTION: go to box 1 and open box 1",
        ):
            self.assertEqual(parse(choice(x)), ("format", None))
        self.assertEqual(settle(d, 50, 0, "format"), "budget_exhausted")
        self.assertEqual(
            advance(initial(d), "look", "format", d)[-1]["content"], FORMAT
        )

    def test_one_action_only(self):
        for x in (
            "ACTION: look; inventory",
            "ACTION: go to box 1 go to table 1",
            "ACTION: run shell",
            "ACTION: open /tmp/files",
        ):
            self.assertEqual(parse(choice(x))[0], "format")
        self.assertEqual(parse(choice("ACTION: look", tool_calls=[{}]))[0], "format")
        self.assertEqual(
            parse(choice(" ACTION: go to nonexistent receptacle 9999 ")),
            ("action", "go to nonexistent receptacle 9999"),
        )
        self.assertEqual(
            parse(choice("ACTION: take cup 7 from desk 22"))[1],
            "take cup 7 from desk 22",
        )

    def test_no_hidden_info(self):
        ob = {
            "observation": "visible",
            "admissible": ["PRIVATE MENU"],
            "game_id": "PRIVATE PATH",
            "won": False,
            "expert_command": "PRIVATE EXPERT",
        }
        w = advance(initial(ob), "ACTION: look", "action", ob)
        self.assertNotIn("PRIVATE", str(w))
        self.assertEqual(w[-1], {"role": "user", "content": "visible"})
        a = Worker("test").args
        self.assertEqual(a[a.index("--network") + 1], "none")
        self.assertNotIn("api.txt", " ".join(a))
        self.assertEqual(sum(x == "--mount" for x in a), 2)

    def test_no_remote_fallback(self):
        model.hermetic()
        from fd9_qwen_model import endpoint

        with self.assertRaises(PermissionError):
            endpoint("https://invalid.example/v1")
        with socket.socket() as s, self.assertRaises(PermissionError):
            s.connect(("192.0.2.1", 443))
        self.assertEqual(
            endpoint("/v1/chat/completions"),
            "http://127.0.0.1:18082/v1/chat/completions",
        )

    def test_episode_isolation(self):
        s = read(W / "smoke/environment.json")
        d = read(R / "environment_checks.json")
        self.assertTrue(d["independent_process_replay_steps"] > 0)
        w = advance(
            initial(s["route"][0]), "PRIVATE episode one", "action", s["route"][1]
        )
        self.assertNotIn("PRIVATE", str(initial(s["route"][0])))
        self.assertNotEqual(w, initial(s["route"][0]))

    def test_receipt_resume(self):
        with tempfile.TemporaryDirectory() as t:
            dest = Path(t)
            wire = [{"role": "user", "content": "visible"}]
            key = "d001"
            req = dict(
                model=model.ALIAS,
                messages=wire,
                stream=False,
                cache_prompt=True,
                seed=3,
                max_tokens=96,
                **model.SAMPLING,
            )
            raw = encode(req)
            (dest / "d001.request.json").write_bytes(raw)
            result = {"choices": [choice("ACTION: look")]}
            save(dest / "d001.response.json", result)
            save(
                dest / "d001.meta.json",
                dict(
                    request_sha256=sha(raw),
                    response_sha256=filehash(dest / "d001.response.json"),
                    counted=3,
                ),
            )
            with patch.object(
                model,
                "server_request",
                side_effect=AssertionError("duplicate generation"),
            ):
                self.assertEqual(model.generate(dest, key, wire, 3, 100)[0], result)
                save(dest / "d002.dispatch.json", {})
                with self.assertRaises(model.Technical):
                    model.generate(dest, "d002", wire, 3, 100)
        self.assertTrue(
            read(R / "environment_checks.json")["expert_free_replay_all_steps"]
        )

    def test_history_exact(self):
        d = read(W / "smoke/environment.json")
        w = initial(d["route"][0])
        for c, ob in zip(d["commands"], d["route"][1:]):
            w = advance(w, "ACTION: " + c, "action", ob)
        self.assertEqual(
            [x["content"] for x in w if x["role"] == "user"],
            [x["observation"] for x in d["route"]],
        )
        self.assertEqual(len(w), 2 + 2 * len(d["commands"]))


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Admission)
    names = [t._testMethodName for t in suite]
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
    update(
        R / "engineering_checks.json",
        dict(
            passed=True,
            checks={k.removeprefix("test_"): True for k in names},
            additional_model_generations_in_unit_tests=0,
        ),
    )
