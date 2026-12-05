"""Offline regression of the local namespace, context pairs, recovery and hard network boundary."""
# ruff: noqa: E402 -- tests can run directly from a checkout without packaging scripts.

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from fd9_qwen_actor import ordinary
from fd9_qwen_context import project
from fd9_qwen_model import (
    Backend,
    Capacity,
    LocalFault,
    TransportInterrupted,
    default_config,
    endpoint,
)
from fd9_qwen_common import digest


def response(body):
    return Mock(content=json.dumps(body).encode(), status_code=200)


class Tests(unittest.TestCase):
    def test_routes_blocked_before_network(self):
        for route in (
            "https://example.invalid/v1/chat/completions",
            "//127.0.0.1:80",
            "/unknown",
            "/v1/chat/completions?redirect=https://example.invalid",
        ):
            with self.assertRaises(PermissionError):
                endpoint(route)
        self.assertEqual(
            endpoint("/v1/chat/completions"),
            "http://127.0.0.1:18082/v1/chat/completions",
        )

    def test_hermetic_child_and_providers(self):
        code = """from fd9_qwen_common import hermetic
import socket
hermetic()
for f in [lambda:socket.getaddrinfo('not-allowed.invalid',443),lambda:open('api.txt')]:
 try:f()
 except PermissionError:continue
 raise AssertionError('escaped local backend boundary')
"""
        r = subprocess.run(
            [sys.executable, "-c", code],
            env={
                **os.environ,
                "PYTHONPATH": str(ROOT / "scripts")
                + os.pathsep
                + str(ROOT / ".local/fd2/extras"),
            },
            cwd=ROOT,
            capture_output=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr[-600:])

    def test_local_recovery_and_id_collision(self):
        data = {
            "model": "qwen3-8b-local",
            "choices": [{"finish_reason": "stop", "message": {"content": "done"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2},
        }
        msg = [{"role": "user", "content": "x"}]
        with (
            tempfile.TemporaryDirectory() as td,
            patch("fd9_qwen_model.server_request", return_value=response(data)) as net,
        ):
            b = Backend(default_config(), Path(td))
            with patch.object(b, "count", return_value=10):
                first = b.generate("actor", "qwen-fixture", msg, phase="preflight")
                (Path(td) / "http/qwen-fixture.response.json").unlink()
                self.assertEqual(
                    first, b.generate("actor", "qwen-fixture", msg, phase="preflight")
                )
                self.assertEqual(net.call_count, 1)
                with self.assertRaises(ValueError):
                    b.generate(
                        "actor",
                        "qwen-fixture",
                        [{"role": "user", "content": "changed"}],
                        phase="preflight",
                    )
                # Simulate loss before, rather than after, the first durable response.
                with b.db() as db:
                    db.execute(
                        "UPDATE calls SET response=NULL,status='dispatched' WHERE id='qwen-fixture'"
                    )
                self.assertEqual(
                    first, b.generate("actor", "qwen-fixture", msg, phase="preflight")
                )
                self.assertEqual(net.call_count, 2)
                with b.db() as db:
                    self.assertEqual(
                        db.execute("SELECT count(*) FROM calls").fetchone()[0], 1
                    )
                    self.assertEqual(
                        db.execute("SELECT count(*) FROM attempts").fetchone()[0], 2
                    )
            self.assertTrue((Path(td) / "http/qwen-fixture.response.json").is_file())

    def test_private_reasoning_and_incomplete_calls_never_execute(self):
        with self.assertRaises(LocalFault):
            ordinary(
                {
                    "finish_reason": "length",
                    "message": {"content": "partial", "reasoning_content": "answer"},
                }
            )
        c = {
            "function": {"name": "search", "arguments": '{"query":"x"}'},
            "id": "q1",
            "type": "function",
        }
        msg, finish = ordinary(
            {
                "finish_reason": "stop",
                "message": {
                    "content": "visible text",
                    "reasoning_content": "private text",
                    "tool_calls": [c],
                },
            }
        )
        self.assertEqual(finish, "tool_calls")
        self.assertNotIn("reasoning_content", msg)
        with self.assertRaises(LocalFault):
            ordinary({"finish_reason": "stop", "message": {"tool_calls": [c, c]}})
        with self.assertRaises(LocalFault):
            ordinary(
                {
                    "finish_reason": "stop",
                    "message": {"content": "<tool_call>{}</tool_call>"},
                }
            )

    def test_projection_keeps_ids_newest_and_fixed_prefix(self):
        class Counter:
            context = 950

            @staticmethod
            def count(ms, tools):
                return len(json.dumps(ms, ensure_ascii=False)) // 3

        def batch(i):
            return [
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": str(i),
                            "function": {
                                "name": "search",
                                "arguments": '{"query":"q"}',
                            },
                        }
                    ],
                },
                {
                    "role": "tool",
                    "tool_call_id": str(i),
                    "content": json.dumps(
                        [{"docid": str(i), "snippet": "abcdef" * 190}]
                    ),
                },
            ]

        base = [
            {"role": "system", "content": "fixed"},
            {"role": "user", "content": "task"},
        ]
        raw = base + batch(1) + batch(2) + batch(3)
        vis, rec = project(Counter(), raw, [], 120)
        self.assertTrue(rec["applied"])
        self.assertEqual(vis[:2], base)
        self.assertEqual(vis[-2:], raw[-2:])
        self.assertEqual(
            [m.get("tool_call_id") for m in raw], [m.get("tool_call_id") for m in vis]
        )
        self.assertEqual(rec["original_sha256"], digest(raw))
        with self.assertRaises(ValueError):
            project(Counter(), raw + [raw[-1]], [], 120)
        with self.assertRaises(Capacity):
            project(Counter(), raw, [], 2000)
        with self.assertRaises(ValueError):
            project(
                Counter(),
                base + [{"role": "assistant", "reasoning_content": "private"}],
                [],
                10,
            )

    def test_local_physical_budget(self):
        with tempfile.TemporaryDirectory() as td:
            b = Backend(default_config(), Path(td))
            with self.assertRaises(ValueError):
                b.generate("actor", "qwen-x", [], phase="validation", probe_max=256)
            with patch.object(b, "count", return_value=32768):
                with self.assertRaises(Capacity):
                    b.generate("actor", "qwen-x", [], phase="validation")

    def test_confirmed_context_error_is_not_generated_again(self):
        fault = Mock(
            content=b'{"error":{"type":"exceed_context_size_error"}}', status_code=400
        )
        with (
            tempfile.TemporaryDirectory() as td,
            patch("fd9_qwen_model.server_request", return_value=fault) as transport,
        ):
            b = Backend(default_config(), Path(td))
            with patch.object(b, "count", return_value=10):
                for _ in range(2):
                    with self.assertRaises(Capacity):
                        b.generate("actor", "qwen-limit", [], phase="preflight")
            self.assertEqual(transport.call_count, 1)

    def test_disconnected_service_preserves_checkpoint_and_single_recovery(self):
        import requests

        with (
            tempfile.TemporaryDirectory() as td,
            patch(
                "fd9_qwen_model.server_request", side_effect=requests.ConnectionError
            ) as transport,
        ):
            b = Backend(default_config(), Path(td))
            with patch.object(b, "count", return_value=10):
                for _ in range(2):
                    with self.assertRaises(TransportInterrupted):
                        b.generate("actor", "qwen-offline", [], phase="preflight")
                with self.assertRaises(LocalFault):
                    b.generate("actor", "qwen-offline", [], phase="preflight")
                with b.db() as db:
                    self.assertEqual(
                        db.execute("SELECT status FROM calls").fetchone()[0],
                        "unconfirmed_after_one_recovery",
                    )
                    self.assertEqual(
                        db.execute(
                            "SELECT count(*) FROM attempts WHERE ended IS NOT NULL"
                        ).fetchone()[0],
                        2,
                    )
            self.assertEqual(transport.call_count, 2)


if __name__ == "__main__":
    unittest.main()
