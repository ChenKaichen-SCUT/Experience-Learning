"""Offline regressions for the FD5 contrasts, causal boundaries, stopping rules and reporting."""

import json
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from common import dump
from fd3_run import CLOSE, finish_messages
from fd5_audit import outcome, select
from fd5_control import reserve, settle
from fd5_diagnose import skeleton
from fd5_report import comparisons, costs
from fd5_run import FirstRun, experience
from fd5_tools import ArmTools
from fd5_wire import BUDGET, decode


class Design(unittest.TestCase):
    def test_arms_and_full_manual(self):
        self.assertEqual(experience("A"), experience("C"))
        self.assertEqual(experience("B"), "")
        with tempfile.TemporaryDirectory() as tmp, patch("fd5_diagnose.FD", Path(tmp)):
            s = skeleton()
            self.assertEqual(s["full_entries"], {"FIND": 10, "VERIFY": 1, "DECIDE": 5})
            self.assertEqual(s["skeleton_entries"], 0)
        with patch(
            "fd5_run.search_schema",
            return_value={"type": "function", "function": {"name": "search"}},
        ):
            for name, expected in (
                ("A", ["search"]),
                ("B", ["search", "read_document"]),
                ("C", ["search", "read_document"]),
            ):
                r = FirstRun("fixture", name, None)
                self.assertEqual([e["function"]["name"] for e in r.schema], expected)
                self.assertEqual(
                    (
                        r.turns,
                        r.tools.used,
                        r.tools.seen,
                        r.cap,
                        r.tools.limit,
                        r.tools.read_limit,
                        r.checkpoint,
                    ),
                    (0, 0, set(), 50, 50, 8, ""),
                )

    def test_wire_and_multi_call_budget_close(self):
        calls = [
            {
                "id": f"t{k}",
                "type": "function",
                "function": {
                    "name": "search",
                    "arguments": json.dumps({"query": "fixture"}),
                },
            }
            for k in range(2)
        ]
        msg = {
            "role": "assistant",
            "reasoning_content": "opaque test fixture",
            "content": None,
            "tool_calls": calls,
        }
        wire = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "q"},
            msg,
            {"role": "tool", "tool_call_id": "t0", "content": "fixture"},
        ]
        close = finish_messages(decode(wire))
        self.assertEqual(
            close[-2], {"role": "tool", "tool_call_id": "t1", "content": BUDGET}
        )
        self.assertEqual(close[-1], {"role": "user", "content": CLOSE})
        self.assertEqual(close[:-2], wire)

    def test_selection_and_missing_denominators(self):
        matrix = {
            "F01": (False, True, False),
            "F02": (True, False, True),
            "F03": (False, True, True),
            "F04": (False, False, False),
            "F05": (None, None, None),
        }
        self.assertEqual(select(matrix)["selected"], ["F01", "F02", "F03", "F04"])
        self.assertEqual(outcome(None, False), "unknown")
        arms = [
            {
                "case": c,
                "arm": a,
                "correct": ok,
                "support": "supported_correct" if ok else "unknown",
                "novel_required_fact_from_read": False,
                "known_usd": 0.01,
                "actor_known_usd": 0.009,
                "unsettled_attempts": 0,
                "total_tool_attempts": 1,
            }
            for c, vs in matrix.items()
            for a, ok in zip("ABC", vs)
        ]
        _, s = comparisons(arms)
        self.assertEqual(s["C-B"]["conservative_net_interval"], [-1, 1])
        self.assertEqual(s["C-A"]["conservative_net_interval"], [0, 2])
        self.assertEqual(s["C-A"]["rescues_with_novel_fact_from_read"], 0)
        self.assertEqual(s["C-A"]["supported_rescues"], 1)

    def test_unsettled_cost(self):
        r = [
            {"kind": "http", "known_cost_usd": None, "reserved_usd": 0.03},
            {"kind": "http", "known_cost_usd": 0.002, "reserved_usd": 0.04},
        ]
        c = costs(r)
        self.assertEqual(
            [c["known_usd"], c["unsettled_reserved_usd"], c["exposure_usd"]],
            [0.002, 0.03, 0.032],
        )

    def test_durable_reservation_cannot_be_respilled(self):
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as ctx:
            root = Path(tmp)
            pr = root / "protocol"
            dump(
                pr / "plan.json",
                {
                    "budget_usd": 1.5,
                    "phase_caps": {"main": 1.2, "local": 0.3},
                    "tool_caps": {"main": 600, "local": 24},
                    "http_caps": {"main": 660, "local": 36},
                },
            )
            ctx.enter_context(patch("fd5_control.FD", root))
            ctx.enter_context(patch("fd5_control.PROTO", pr))
            ctx.enter_context(patch("fd5_control.remaining", return_value=120))
            a = {"purpose": "actor", "arm": "LC"}
            reserve("a", "http", a, 0.1, 0.025)
            with self.assertRaises(RuntimeError):
                reserve("b", "http", a, 0.1, 0.025)
            settle("a", status="unsettled", known_cost_usd=None)
            with self.assertRaises(RuntimeError):
                reserve("a", "http", a, 0.01, 0)
            with self.assertRaises(RuntimeError):
                reserve("b", "http", a, 0.2, 0.025)
            reserve("b", "http", a, 0.17, 0.025)
            settle("b", status="ok", known_cost_usd=0.001)
            with self.assertRaises(RuntimeError):
                settle("b", status="ok", known_cost_usd=0.002)


class ToolLimits(unittest.IsolatedAsyncioTestCase):
    async def test_batch_visibility_and_read_denials(self):
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as ctx:
            root = Path(tmp)
            ctx.enter_context(patch("fd5_tools.FD", root))
            ctx.enter_context(patch("fd5_tools.reserve"))
            ctx.enter_context(patch("fd5_tools.settle"))
            tool = ArmTools("fixture", "B", None, limit=10, read_limit=8)

            async def fake(mcp, ident, query, purpose, **meta):
                return {
                    "query": query,
                    "docs": [{"docid": "candidate"}],
                    "tool_str": "fixture receipt",
                }

            ctx.enter_context(patch("fd5_tools.fetch", fake))
            start = frozenset(tool.seen)
            await tool.execute("search", {"query": "fixture"}, 1, "c0", start)
            denied = json.loads(
                await tool.execute(
                    "read_document", {"docid": "candidate", "page": 0}, 1, "c1", start
                )
            )
            self.assertEqual(denied["error"], "unseen_document")
            for n in range(2, 9):
                await tool.execute(
                    "read_document",
                    {"docid": "unseen"},
                    2,
                    f"c{n}",
                    frozenset(tool.seen),
                )
            denied = json.loads(
                await tool.execute(
                    "read_document",
                    {"docid": "candidate"},
                    3,
                    "c9",
                    frozenset(tool.seen),
                )
            )
            self.assertEqual(denied["error"], "reading_allowance_exhausted")
            self.assertEqual(
                (tool.used, tool.read_attempts, tool.denied_reads), (10, 8, 1)
            )
            with self.assertRaises(ValueError):
                await tool.execute("search", {"query": "extra"}, 4, "over", tool.seen)


class OperationEnvelope(unittest.IsolatedAsyncioTestCase):
    async def test_total_limit_replies_to_every_id(self):
        from types import SimpleNamespace

        from fd5_run import EvaluationAgent

        tools = SimpleNamespace(used=49, limit=50, searches=49, seen=set())

        async def execute(name, args, turn, ident, visible):
            tools.used += 1
            tools.searches += 1
            return "the remaining actual receipt"

        tools.execute = execute
        run = SimpleNamespace(
            tools=tools,
            turns=10,
            denials=[],
            fault=None,
            prior_searches=0,
            persist=lambda: None,
        )
        agent = SimpleNamespace(run=run)
        state = SimpleNamespace(
            messages=[],
            steps=[],
            retrieved_docids=[],
            status="running",
            search_count=49,
        )
        calls = [
            {"name": "search", "args": {"query": "synthetic"}, "id": f"id-{i}"}
            for i in range(3)
        ]
        await EvaluationAgent._run_tools(agent, state, calls)
        self.assertEqual(
            (tools.used, state.search_count, state.status), (50, 50, "max_search")
        )
        self.assertEqual(
            [m.tool_call_id for m in state.messages], ["id-0", "id-1", "id-2"]
        )
        self.assertEqual(
            [m.content for m in state.messages],
            ["the remaining actual receipt", BUDGET, BUDGET],
        )
        self.assertEqual(len(run.denials), 2)

    async def test_truncated_output_is_unknown_and_never_resampled(self):
        from common import dump
        from fd5_score import score

        with tempfile.TemporaryDirectory() as tmp, ExitStack() as ctx:
            root = Path(tmp)
            ctx.enter_context(patch("fd5_run.FD", root))
            ctx.enter_context(patch("fd5_score.FD", root))
            ctx.enter_context(
                patch(
                    "fd5_run.search_schema",
                    return_value={"type": "function", "function": {"name": "search"}},
                )
            )
            scorer = ctx.enter_context(
                patch(
                    "fd5_score.send",
                    side_effect=AssertionError("Unexpected grader call"),
                )
            )
            r = FirstRun("fixture", "C", None)
            initial = {
                "case": "fixture",
                "arm": "C",
                "status": "truncated",
                "final_text": "",
                "turns": 2,
            }
            dump(root / "runs/fixture-C.trajectory.json", initial)
            self.assertEqual(await r.go(), initial)
            self.assertIsNone(score("fixture", "C")["correct"])
            self.assertIsNone(score("fixture", "C")["correct"])
            scorer.assert_not_called()

    async def test_real_tokenizer_preserves_page_boundaries(self):
        from fd4_tools import page_of, reader

        _, tokenizer = reader()
        text = "图书目录记录和近代史。 Archives and café. " * 500
        part, more, chars, span, tokens = page_of(text, tokenizer, 0)
        following, _rest, c2, s2, n2 = page_of(text, tokenizer, 1)
        self.assertTrue(more)
        self.assertEqual(chars[1], c2[0])
        self.assertEqual(span[1], s2[0])
        self.assertEqual(text[chars[0] : c2[1]], part + following)
        self.assertLessEqual(max(tokens, n2), 4096)
        with self.assertRaisesRegex(ValueError, "page_out_of_range"):
            page_of(text, tokenizer, -1)
        with self.assertRaisesRegex(ValueError, "page_out_of_range"):
            page_of(text, tokenizer, 999)


if __name__ == "__main__":
    unittest.main()
