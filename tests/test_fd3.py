"""Offline FD3 checks for admission, deterministic validation sampling, scoring and sealed prefixes."""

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
import fd3_control as ctl
import fd3_score
from common import ART, canonical, dump, read, sha
from fd3_paths import FD, P
from fd3_sample import ordered, stratum


class BudgetTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        base = Path(d.name)
        for name, value in (
            ("FD", base / "fd3"),
            ("PROTO", base / "protocol"),
            ("clock", lambda: 1000),
        ):
            self.enterContext(patch.object(ctl, name, value))
        self.ph = {"phase": "A", "end_utc": "1970-01-01T00:40:00+00:00"}
        self.enterContext(patch.object(ctl, "phase", lambda: self.ph))
        dump(ctl.FD / "system/ready.json", {})
        dump(ctl.PROTO / "timing_amendment.json", {"wall_clock_limit_active": False})
        dump(
            ctl.PROTO / "plan.json",
            {
                "budget_usd": 1,
                "phase_caps": {"A": 0.7, "C": 0.3},
                "paid_attempts": 470,
                "search_attempts": 470,
                "experiment_cutoff_utc": "1970-01-01T00:50:00+00:00",
            },
        )

    def test_independent_deadline_and_phase_holds(self):
        self.assertEqual(ctl.deadline(), 2400)
        with self.assertRaises(RuntimeError):
            ctl.reserve("a", "http", {"purpose": "actor"}, 0.67, 0.04)
        ctl.reserve("a", "http", {"purpose": "actor"}, 0.65, 0.04)
        ctl.settle("a", status="unsettled", known_cost_usd=None)
        with self.assertRaises(RuntimeError):
            ctl.reserve("duplicate", "http", {"purpose": "actor"}, 0.06)
        self.ph["phase"] = "C"
        ctl.reserve("c", "http", {"purpose": "actor"}, 0.26, 0.04)
        ctl.settle("c", status="ok", known_cost_usd=0.01)
        with self.assertRaises(RuntimeError):
            ctl.reserve("d", "http", {"purpose": "actor"}, 0.26, 0.04)
        self.ph["phase"] = "B"
        with self.assertRaises(RuntimeError):
            ctl.reserve("wrongphase", "search", {"purpose": "actor"})
        self.ph["phase"] = "A"
        with (
            patch.object(ctl, "clock", return_value=2401),
            self.assertRaises(TimeoutError),
        ):
            ctl.reserve("late", "http", {"purpose": "actor"})

    def test_unknown_network_hold_and_closed_stage(self):
        ctl.reserve("offline", "http", {"purpose": "actor"}, 0.08)
        ctl.settle(
            "offline",
            status="unsettled",
            known_cost_usd=None,
            error_type="ConnectionError",
        )
        self.assertIsNone(ctl.rows()[0]["known_cost_usd"])
        self.assertEqual(ctl.rows()[0]["reserved_usd"], 0.08)
        dump(ctl.FD / "system/closed.json", {})
        with self.assertRaises(RuntimeError):
            ctl.reserve("late", "http", {"purpose": "actor"})

    def test_truncation_never_scored_as_incorrect(self):
        path = ctl.FD / "runs/Test-O.trajectory.json"
        dump(path, {"status": "truncated", "final_text": "Partial fictional output."})
        with (
            patch.object(fd3_score, "FD", ctl.FD),
            patch.object(
                fd3_score, "send", side_effect=AssertionError("No judge on truncation")
            ),
        ):
            out = fd3_score.score("Test", "O")
        self.assertIsNone(out["correct"])


class SampleTest(unittest.TestCase):
    def test_partial_pairs_and_empty_final_do_not_become_success(self):
        from fd3_report import outcome, transition
        self.assertEqual(transition("incorrect", "unknown"), "unknown")
        self.assertEqual(transition("not_started", "correct"), "unknown")
        self.assertEqual(transition("correct", "incorrect"), "correct_to_incorrect")
        self.assertEqual(outcome({"status": "natural_no_answer", "final_text": ""}, {"correct": False}), "unknown")
        self.assertEqual(outcome({"status": "truncated", "final_text": "incomplete"}, {"correct": True}), "unknown")

    @unittest.skipUnless(
        (FD / "sample_private.json").is_file(),
        "validation-only private projections unavailable",
    )
    def test_recompute_whole_queue(self):
        from fd1_sources import MODELS, PRIVATE, scan_ids, verified_splits

        ids = scan_ids()
        val = set(verified_splits()["validation"])
        seen = {s["qid"] for s in read(PRIVATE / "chosen.json")}
        excluded = seen.copy()
        scores = read(PRIVATE / "scores_private.json")
        review = read(ROOT / "protocol/fd1/grade_review.json")
        pools = {}
        for n, q in enumerate(ids, 1):
            if q in seen:
                continue
            label = stratum(
                [
                    review.get(f"S{n:02}-{m}", [scores[q][m]["outcome"]])[0]
                    for m in MODELS
                ]
            )
            pools.setdefault(label, set()).add(q)
        extra = ordered(val - set(ids) - seen, "screen")[:12]
        screening = read(FD / "screen.json")
        self.assertEqual(set(extra), set(screening))
        for q, ds in screening.items():
            if (
                stratum([ds.get(m, {}).get("outcome", "unknown") for m in MODELS])
                == "mixed"
            ):
                pools.setdefault("mixed", set()).add(q)
        targets = [
            "both_incorrect",
            "both_correct",
            "both_incorrect",
            "mixed",
            "both_incorrect",
            "both_correct",
            "both_incorrect",
            "mixed",
        ]
        private = read(FD / "sample_private.json")
        public = read(P / "sample_manifest.redacted.json")["cases"]
        self.assertEqual(len(private), 8)
        for want, s, p in zip(targets, private, public):
            pool = pools.get(want, set()) - seen
            selected = ordered(pool or (val - set(ids) - set(extra) - seen), "sample")[
                0
            ]
            self.assertEqual(selected, s["qid"])
            self.assertIn(selected, val)
            self.assertNotIn(selected, excluded)
            self.assertEqual(sha(selected.encode()), p["qid_sha256"])
            seen.add(selected)


@unittest.skipUnless(
    importlib.util.find_spec("langchain_core")
    and (ROOT / "vendor/finder/src").is_dir()
    and (ART / "experience/deepseek/finder.md").is_file(),
    "pinned upstream runtime unavailable",
)
class RepairTest(unittest.TestCase):
    def prefix(self, n):
        from search_ttl.agent.prompts import render_system_prompt, render_user_prompt

        docs = [
            {
                "docid": str(i),
                "score": 1 - i / 10,
                "snippet": "Synthetic window " + str(i),
            }
            for i in range(5)
        ]
        text = json.dumps(docs)
        question = "What is the fictional archive's shelf?"
        wire = [
            {
                "role": "system",
                "content": render_system_prompt(
                    (ART / "experience/deepseek/finder.md").read_text(encoding="utf8")
                ),
            },
            {"role": "user", "content": render_user_prompt(question, template="bcp")},
        ]
        calls = [
            {
                "type": "function",
                "id": "old" + str(i),
                "function": {
                    "name": "search",
                    "arguments": json.dumps({"query": "synthetic example " + str(i)}),
                },
            }
            for i in range(n)
        ]
        wire.append(
            {
                "role": "assistant",
                "content": "",
                "reasoning_content": "Synthetic continuity.",
                "tool_calls": calls,
            }
        )
        wire.extend(
            {"role": "tool", "tool_call_id": c["id"], "content": text} for c in calls
        )
        return question, wire, docs

    def test_wire_and_batch_boundaries(self):
        import fd3_resume as r

        _, wire, _ = self.prefix(2)
        msg, t, s, docs = r.decode_boundary(wire)
        self.assertEqual((t, s, len(docs)), (1, 2, 5))
        self.assertEqual(r.wire_messages(msg), wire)
        with self.assertRaises(ValueError):
            r.decode_boundary(wire[:-1])
        wrong = wire[:-1] + [{**wire[-1], "tool_call_id": "unexpected"}]
        with self.assertRaises(ValueError):
            r.decode_boundary(wrong)

    def test_same_prefix_only_one_change_and_true_remaining_search(self):
        import fd3_resume as r
        import fd3_run as base

        q, wire, docs = self.prefix(49)
        initial = r.decode_boundary(wire)
        reminder = "Check the relation in the visible material."
        captured = {}
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            dump(root / "runs/Z.input.json", {"question": q})
            for arm in ["R0", "R1"]:
                sends = []
                fetched = []

                def fake_send(id, purpose, body, **meta):
                    sends.append(body)
                    if purpose == "actor":
                        msg = {
                            "role": "assistant",
                            "content": "",
                            "reasoning_content": "Synthetic response.",
                            "tool_calls": [
                                {
                                    "type": "function",
                                    "id": "new" + str(i),
                                    "function": {
                                        "name": "search",
                                        "arguments": json.dumps(
                                            {"query": "synthetic new " + str(i)}
                                        ),
                                    },
                                }
                                for i in range(2)
                            ],
                        }
                    else:
                        msg = {
                            "role": "assistant",
                            "content": "Explanation: A fictional shelf.\nExact Answer: North\nConfidence: 90%",
                        }
                    return {
                        "choices": [
                            {
                                "message": msg,
                                "finish_reason": "tool_calls"
                                if purpose == "actor"
                                else "stop",
                            }
                        ]
                    }

                async def fake_fetch(conn, ident, query, purpose, **meta):
                    fetched.append(query)
                    text = json.dumps(docs)
                    return {
                        "wire": [{"type": "text", "text": text}],
                        "docs": docs,
                        "tool_str": text,
                    }

                with (
                    patch.object(r, "FD", root),
                    patch.object(base, "FD", root),
                    patch.object(r, "frozen_boundary", return_value=initial),
                    patch.object(base, "send", fake_send),
                    patch.object(r, "send", fake_send),
                    patch.object(base, "fetch", fake_fetch),
                    patch.object(
                        base,
                        "search_schema",
                        return_value={
                            "type": "function",
                            "function": {"name": "search"},
                        },
                    ),
                ):
                    run = r.BranchRun(
                        {"case": "Z", "prefix_sha256": sha(canonical(wire))},
                        arm,
                        None,
                        reminder,
                    )
                    result = asyncio.run(run.go())
                self.assertEqual(
                    (result["searches"], result["added_search_cap"], result["status"]),
                    (1, 1, "budget_final"),
                )
                self.assertEqual(len(fetched), 1)
                self.assertNotIn("tools", sends[-1])
                self.assertEqual(len(sends), 2)
                captured[arm] = sends
        a, b = captured["R0"], captured["R1"]
        self.assertEqual(a[0]["messages"], wire)
        self.assertEqual(
            b[0]["messages"], wire + [{"role": "user", "content": reminder}]
        )
        self.assertEqual(a[-1], b[-1])
