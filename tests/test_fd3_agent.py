"""Exercise the upstream agent with synthetic model/tool responses and no outbound network."""

import asyncio
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common import ART, dump


@unittest.skipUnless(
    importlib.util.find_spec("langchain_core")
    and (ROOT / "vendor/finder/src").is_dir()
    and (ART / "experience/deepseek/finder.md").exists(),
    "local pinned runtime and official checkout required",
)
class AgentTest(unittest.TestCase):
    def run_fixture(self, arm, reminder, limit=3, force_close=False):
        import fd3_run as runner
        from fd2_upstream import evaluation

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            dump(
                root / "runs/V01.input.json",
                {"question": "Where is the fictional sample archive?"},
            )
            wires = []
            tool_wire = [
                {
                    "type": "text",
                    "text": json.dumps(
                        [
                            {
                                "docid": str(i),
                                "score": 1 - i * 0.1,
                                "snippet": "Synthetic." + str(i),
                            }
                            for i in range(5)
                        ]
                    ),
                }
            ]

            async def fake_fetch(conn, ident, q, purpose, **meta):
                return {
                    "wire": tool_wire,
                    "docs": json.loads(tool_wire[0]["text"]),
                    "tool_str": json.dumps(json.loads(tool_wire[0]["text"])),
                }

            def fake_send(ident, purpose, payload, **meta):
                wires.append((purpose, payload, meta))
                if len(wires) == 1:
                    msg = {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "Synthetic continuity marker",
                        "tool_calls": [
                            {
                                "type": "function",
                                "id": "call" + str(i),
                                "function": {
                                    "name": "search",
                                    "arguments": json.dumps(
                                        {"query": "sample" + str(i)}
                                    ),
                                },
                            }
                            for i in range(limit + 1 if force_close else 1)
                        ],
                    }
                else:
                    msg = {
                        "role": "assistant",
                        "content": "Explanation: Synthetic evidence.\\nExact Answer: North\\nConfidence: 80%".replace(
                            "\\n", "\n"
                        ),
                    }
                return {
                    "choices": [
                        {
                            "finish_reason": "tool_calls"
                            if msg.get("tool_calls")
                            else "stop",
                            "message": msg,
                        }
                    ]
                }

            with (
                patch.object(runner, "FD", root),
                patch.object(
                    runner,
                    "search_schema",
                    return_value={"type": "function", "function": {"name": "search"}},
                ),
                patch.object(runner, "fetch", fake_fetch),
                patch.object(runner, "send", fake_send),
            ):
                run = runner.ArmRun("V01", arm, None, reminder)
                run.plan = dict(run.plan, search_per_arm=limit)
                result = asyncio.run(run.go())
            self.assertEqual(result["extracted_answer"], "North")
            self.assertEqual(
                evaluation("answer_extract").extract_exact_answer(result["final_text"]),
                "North",
            )
            return wires, result

    def test_round_trip_and_exact_system(self):
        calls, result = self.run_fixture("O", "", 3)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["searches"], 1)
        messages = calls[1][1]["messages"]
        self.assertEqual(
            messages[2]["reasoning_content"], "Synthetic continuity marker"
        )
        self.assertEqual(
            messages[2]["tool_calls"][0]["id"], messages[3]["tool_call_id"]
        )
        self.assertEqual(len(json.loads(messages[3]["content"])), 5)
        self.assertNotIn("target", calls[0][1])

    def test_original_fifty_search_limit_with_overfull_batch(self):
        calls, result = self.run_fixture("O", "", 50, True)
        self.assertEqual(result["searches"], 50)
        self.assertEqual(sum(e["kind"] == "search" for e in result["events"]), 50)
        self.assertEqual(result["status"], "budget_final")
        messages = [m for m in calls[-1][1]["messages"] if m["role"] == "tool"]
        self.assertEqual(len(messages), 51)
        self.assertTrue(messages[-1]["content"].startswith("(search budget exhausted"))

    def test_multicall_closes_with_every_tool_id(self):
        pairs = [self.run_fixture(a, "", 2, True) for a in ("O", "M")]
        for calls, result in pairs:
            self.assertEqual(result["searches"], 2)
            self.assertEqual(result["status"], "budget_final")
            self.assertEqual([p for p, _, _ in calls], ["actor", "terminal"])
            self.assertNotIn("tools", calls[-1][1])
            wire = calls[-1][1]["messages"]
            self.assertEqual(
                [m["tool_call_id"] for m in wire if m["role"] == "tool"],
                ["call0", "call1", "call2"],
            )
            self.assertFalse(calls[-1][2]["checkpoint_seen"])
        self.assertEqual(pairs[0][0][-1][1], pairs[1][0][-1][1])

    def test_no_old_reminder_in_any_baseline_request(self):
        a, _ = self.run_fixture("O", "")
        b, _ = self.run_fixture("O", "irrelevant synthetic FD2 reminder")
        self.assertEqual(a[0][1], b[0][1])
        self.assertEqual(a[1][1], b[1][1])
        self.assertFalse(b[1][2]["checkpoint_seen"])
