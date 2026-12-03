"""No-network checks for regenerated boundaries, per-arm capabilities, billing and terminal handling."""

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import fd4_control as ctl
import fd4_tools as ft
from common import canonical, dump, sha
from fd3_resume import decode_boundary
from fd3_run import CLOSE, finish_messages, wire_messages
from fd4_history import get_boundary
from fd4_http import payload
from fd4_paths import P, read
from fd4_report import transition
from fd4_run import Cutoff, DiagnosticRun, LoggedModel, branch_query


class Chars:
    def __call__(self, text, **kwargs):
        return {"offset_mapping": [(i, i + 1) for i in range(len(text))]}

    def encode(self, text, **kwargs):
        return list(text)


def synthetic():
    docs = [{"docid": str(i), "score": 1.0, "snippet": "synthetic"} for i in range(5)]
    return [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "question"},
        {
            "role": "assistant",
            "content": "",
            "reasoning_content": "synthetic continuation",
            "tool_calls": [
                {
                    "id": "fake-call",
                    "type": "function",
                    "function": {
                        "name": "search",
                        "arguments": json.dumps({"query": "synthetic query"}),
                    },
                }
            ],
        },
        {"role": "tool", "tool_call_id": "fake-call", "content": json.dumps(docs)},
    ]


class Boundaries(unittest.TestCase):
    def test_wire_and_missing_id(self):
        wire = synthetic()
        msg, t, s, docs = decode_boundary(wire)
        self.assertEqual((t, s, len(docs)), (1, 1, 5))
        self.assertEqual(wire_messages(msg), wire)
        wire[-1]["tool_call_id"] = "wrong"
        with self.assertRaises(ValueError):
            decode_boundary(wire)

    def test_real_original_prefixes_and_schema(self):
        for case, (t, s) in {
            "T07": (3, 3),
            "T02": (2, 4),
            "T03": (5, 10),
            "V01": (6, 6),
        }.items():
            spec, (msg, turn, search, _) = get_boundary(case)
            self.assertEqual((turn, search), (t, s))
            self.assertEqual(sha(canonical(wire_messages(msg))), spec["prefix_sha256"])
        for arm, k in (("S", 1), ("R", 2)):
            run = DiagnosticRun("T07", arm, None)
            self.assertEqual(len(run.schema), k)
            self.assertFalse(run.checkpoint)
        for a in ("Q0", "Q1"):
            r = DiagnosticRun("T03", a, None)
            self.assertEqual(len(r.schema), 1)
            self.assertEqual(
                sha(branch_query("T03", a).encode()),
                read(P / "relation_plan.json")[a.lower() + "_sha256"],
            )

    def test_control_observation_does_not_impersonate_actor(self):
        run = DiagnosticRun("T03", "Q1", None)

        async def fake(client, ident, query, purpose, **meta):
            self.assertEqual(purpose, "controller")
            return {
                "docs": [{"docid": "new-local-id"}],
                "tool_str": "five genuine text blocks in production",
            }

        with patch("fd4_tools.fetch", fake):
            body = asyncio.run(run.observe("search", {"query": "synthetic"}))
        self.assertIn(body, run.controller[0])
        self.assertIn("controller executed one search", run.controller[0])
        self.assertIn("new-local-id", run.tools.seen)
        self.assertEqual((run.tools.used, run.turns), (1, 0))
        self.assertEqual(run.boundary[0][-1].type, "tool")
        self.assertNotIn("new-local-id", DiagnosticRun("T03", "Q0", None).tools.seen)

    def test_truncation_never_graded_as_wrong(self):
        run = DiagnosticRun("T02", "S", None)
        run.persist = lambda: None
        example = {"choices": [{"finish_reason": "length", "message": {"content": ""}}]}
        with patch("fd4_run.send", return_value=example), self.assertRaises(Cutoff):
            asyncio.run(LoggedModel(run).ainvoke(run.boundary[0]))
        self.assertEqual(run.fault, "truncated_model_output")
        self.assertEqual(transition(None, False), "unknown")
        self.assertEqual(transition(True, None), "unknown")
        self.assertEqual(transition(True, False), "harmed")

    def test_close_matches_tool_ids_and_uses_full_limit(self):
        wire = synthetic()
        msg, *_ = decode_boundary(wire)
        end = finish_messages(msg[:-1])
        self.assertEqual(end[-2]["tool_call_id"], "fake-call")
        self.assertEqual(end[-1]["content"], CLOSE)
        body = payload(end)
        self.assertNotIn("tools", body)
        self.assertEqual(body["max_tokens"], 16384)


class Reading(unittest.TestCase):
    def test_pagination_and_out_of_range(self):
        text = " abc中文\nXYZ "
        first = ft.page_of(text, Chars(), 0, 5)
        second = ft.page_of(text, Chars(), 1, 5)
        third = ft.page_of(text, Chars(), 2, 5)
        self.assertEqual(first[0] + second[0] + third[0], text)
        self.assertEqual([first[2], second[2], third[2]], [[0, 5], [5, 10], [10, 11]])
        self.assertFalse(third[1])
        for args in ((text, 3), (text, -1), ("", 0), (text, True)):
            with self.assertRaises(ValueError):
                ft.page_of(args[0], Chars(), args[1], 5)

    def test_seen_only_private_to_arm_and_attempt_accounting(self):
        tool = ft.ArmTools("fake", "R", None, ["seen"], 6)
        with (
            patch("fd4_tools.reserve"),
            patch("fd4_tools.settle"),
            patch("fd4_tools.save"),
            patch("fd4_tools.reader") as source,
        ):
            denied = json.loads(
                asyncio.run(tool.execute("read_document", {"docid": "future"}, 1))
            )
            self.assertEqual(denied["error"], "unseen_document")
            source.assert_not_called()
            source.return_value = ({"seen": "synthetic text"}, Chars())
            actual = json.loads(
                asyncio.run(tool.execute("read_document", {"docid": "seen"}, 2))
            )
            self.assertEqual(actual["text"], "synthetic text")
            self.assertIn(
                "exhausted",
                asyncio.run(tool.execute("read_document", {"docid": "seen"}, 3)),
            )
        self.assertEqual((tool.used, tool.reads, tool.searches), (2, 2, 0))
        other = ft.ArmTools("fake", "S", None, [], 6)
        self.assertNotIn("seen", other.seen)
        self.assertEqual(
            asyncio.run(other.execute("read_document", {"docid": "seen"}, 1)),
            "Unknown tool.",
        )

    def test_positive_selection_ignores_content(self):
        w = synthetic()
        last = json.loads(w[-1]["content"])
        other = dict(w[-1], content=json.dumps([last[1], last[0], *last[2:]]))
        self.assertEqual(ft.ranked_prefix_document([*w, other]), "0")


class Budget(unittest.TestCase):
    def test_account_limit_floor_unknown_and_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            dump(
                p / "plan.json",
                {
                    "budget_usd": 0.5,
                    "phase_caps": {"D1": 0.2, "D2": 0.3},
                    "http_cap": 90,
                    "tool_caps": {"D1": 30, "D2": 32, "calibration": 3},
                },
            )
            with (
                patch.object(ctl, "FD", p),
                patch.object(ctl, "PROTO", p),
                patch.object(ctl, "remaining", return_value=100),
            ):
                ctl.reserve("one", "http", {"purpose": "actor", "arm": "S"}, 0.12, 0.05)
                ctl.settle("one", status="unsettled", known_cost_usd=None)
                with self.assertRaises(RuntimeError):
                    ctl.reserve(
                        "two", "http", {"purpose": "actor", "arm": "S"}, 0.06, 0.03
                    )
                with self.assertRaises(RuntimeError):
                    ctl.reserve("one", "http", {"purpose": "actor", "arm": "S"}, 0.01)
                ctl.reserve("three", "http", {"purpose": "actor", "arm": "Q0"}, 0.29)
                ctl.settle("three", status="ok", known_cost_usd=0.001)
                self.assertEqual(len(ctl.rows("http")), 2)
                with (
                    patch.object(ctl, "remaining", return_value=0),
                    self.assertRaises(TimeoutError),
                ):
                    ctl.reserve("late", "search", {"purpose": "actor", "arm": "R"})

    def test_scoring_uses_an_isolated_prior_support_label(self):
        from fd4_score import score

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("fd4_score.FD", Path(tmp)),
            self.assertRaisesRegex(RuntimeError, "support"),
        ):
            score("synthetic", "S")


if __name__ == "__main__":
    unittest.main()
