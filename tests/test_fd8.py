"""FD8 contracts; native and private receipt checks run on the installed research workstation."""

import asyncio
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from experiment_runtime.scheduler import coordinator
from fd8_common import (
    ARMS,
    FD,
    LOCAL,
    ROOT,
    P,
    R,
    array,
    filehash,
    read,
    sha,
    tool,
)


class PublicChecks(unittest.TestCase):
    def test_frozen_assets_and_distinct_same_name_tools(self):
        for v in read(P / "assets.lock.json").values():
            for f, h in v.get("files", {}).items():
                self.assertEqual(filehash(ROOT / f), h)
        a, b = tool("G-B"), tool("G-R")
        self.assertEqual(a[1]["name"], b[1]["name"])
        self.assertNotEqual(sha(a[0].encode()), sha(b[0].encode()))

    def test_selection_scope_and_order(self):
        q = read(P / "new_queue.json")
        s = [x["qid_sha256"] for x in q["cases"]]
        self.assertEqual(len(set(s)), 12)
        self.assertFalse(set(s) & set(q["exclusions"]))
        self.assertEqual(
            [r["cohort"] for r in q["cases"]], ["core"] * 8 + ["reserve"] * 4
        )
        for arm in ARMS:
            pos = [sum(x["order"][i] == arm for x in q["cases"]) for i in range(5)]
            self.assertLessEqual(max(pos) - min(pos), 1)

    def test_archived_replay_and_blind_barrier(self):
        rows = array(R / "offline_replay.jsonl")
        bad = [x for x in rows if x["case"] == "F03" and x["arm"] == "G-B"]
        self.assertEqual(len(bad), 6)
        self.assertTrue(
            all(x["trace"]["intermediate_reconstructs_native"] for x in bad)
        )
        self.assertTrue(
            any(
                r["field"] and r["arm"] == "G-B"
                for r in rows
                if r["case"] in ("T07", "N01")
            )
        )
        self.assertEqual(
            read(P / "review.lock.json")["pass_A_sha256"],
            filehash(P / "blind_intents.lock.json"),
        )

    def test_common_router_and_matched_ids(self):
        if not (FD / "system/common-router.json").exists():
            self.skipTest("Private historical replay")
        rows = read(FD / "system/common-router.json")["guards"]
        self.assertEqual(len(rows), 24)
        self.assertTrue(all(r["same_as_reference"] for r in rows))

    def test_budgets_and_equal_payload_only_offline(self):
        p = read(P / "plan.json")
        self.assertEqual(
            (p["fresh_operations"], p["fresh_decisions"], p["provider_max_output"]),
            (50, 50, 393216),
        )
        self.assertEqual(read(P / "local_plan.json")["operations"], 6)
        rows = array(R / "offline_calls.redacted.jsonl")
        self.assertTrue(all(1 <= r["attempt"] <= 4 for r in rows))
        self.assertTrue(any(r["l2_cut4096"] for r in rows))
        self.assertTrue(
            all(not r["field_spans_4096"] or r["field_spans"] for r in rows)
        )


@unittest.skipUnless(
    (LOCAL / "fd2/data/tokenizer").is_dir(), "Installed FINDER resources required"
)
class NativeChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from parallel_experiment import activate_host

        cls.tmp = TemporaryDirectory()
        cls.ctx = coordinator(Path(cls.tmp.name), "smoke")
        cls.rt = cls.ctx.__enter__()
        activate_host(cls.rt.directory)

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)
        cls.tmp.cleanup()

    def test_seen_permissions_regex_unicode_and_ipc(self):
        from fd4_tools import page_of, reader
        from fd6_sandbox import execute
        from fd8_tools import cut_tokens

        _, tok = reader()
        for a in ("G-B", "G-D", "G-R", "6-read", "6-inspect", "6-open"):
            code = tool(a)[0]
            d = {"docid": "unknown", "query": "needle"}
            denied = execute(
                code, d, {"public"}, lambda _: self.fail("Unauthorized getter")
            )
            self.assertTrue(denied["accesses"])
            self.assertFalse(denied["accesses"][0]["allowed"])
        s = "ab😀文 " * 5000
        p0 = page_of(s, tok, 0)
        p1 = page_of(s, tok, 1)
        self.assertTrue(p0[1])
        self.assertEqual(p0[2][1], p1[2][0])
        self.assertTrue(s.startswith(p0[0] + p1[0]))
        cut, _ = cut_tokens(s, 1024, tok)
        self.assertTrue(s.startswith(cut))
        self.assertLessEqual(len(tok.encode(cut, add_special_tokens=False)), 1024)
        bad = execute(
            tool("G-B")[0], {"docid": "s", "pattern": "("}, {"s"}, lambda _: s
        )
        self.assertIn("invalid pattern", bad["result"].lower())
        long = execute(tool("G-R")[0], {"docid": "s"}, {"s"}, lambda _: "z" * 530000)
        self.assertTrue("error" in str(long).lower() or "ipc" in str(long).lower())

    def test_arm_registration_and_same_batch_denials(self):
        from fd8_runner import Agent, Run

        for c, phase in [("F03", "local"), ("U01", "core")]:
            for arm in ARMS[1:] if phase == "local" else ARMS:
                r = Run(c, arm, phase, None)
                self.assertEqual(bool(r.base["schemas"]), phase == "core")
                self.assertNotIn("target", r.base)
                self.assertEqual(len(r.assets["experience"]), 0)
        r = Run("F03", "G-B", "local", None)
        r.used = r.cap - 1
        saved = set(r.seen)

        async def operate(name, args, ident, seen):
            self.assertEqual(seen, saved)
            r.used += 1
            r.seen.add("newly-produced")
            return {"ok": True, "text": "result"}

        r.operate = operate
        ag = object.__new__(Agent)
        ag.r = r
        state = SimpleNamespace(steps=[], messages=[], status="running")
        batch = [
            {"name": "read_document", "args": {"docid": "x"}, "id": str(i)}
            for i in range(3)
        ]
        asyncio.run(ag._run_tools(state, batch))
        self.assertEqual([m.tool_call_id for m in state.messages], ["0", "1", "2"])
        self.assertEqual(len(r.denials), 2)
        self.assertEqual(state.status, "max_search")
