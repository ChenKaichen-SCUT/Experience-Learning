"""Public concurrency and recovery tests; no provider credentials, GPU or FD7 private files required."""

import asyncio
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager, nullcontext
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from common import canonical, read, sha
from experiment_runtime import payment
from experiment_runtime.dispatch import PendingCallsFirst
from experiment_runtime.scheduler import coordinator, immutable, ordered, sole_owner


class Transport:
    def __init__(self):
        self.sent = []
        self.funds = 100
        self.action = lambda: None
        self.fingerprint = "pinned"
        self.code = 200

    def open(self):
        return nullcontext(None)

    def start(self, ident):
        return datetime.now(UTC).isoformat()

    def balance(self, connection):
        return {"USD": self.funds}

    def exchange(self, connection, ident, raw):
        self.sent.append(ident)
        self.action()
        return {
            "http_status": self.code,
            "observed_utc": self.start(ident),
            "provider_request_sha256": sha(ident.encode()),
            "data": {
                "model": "model",
                "system_fingerprint": self.fingerprint,
                "choices": [{"finish_reason": "stop"}],
                "usage": {
                    "total_tokens": 5,
                    "prompt_tokens": 3,
                    "completion_tokens": 2,
                    "prompt_cache_hit_tokens": 1,
                    "prompt_cache_miss_tokens": 2,
                },
            },
        }


def fixture_control(directory):
    for name in ("protocol", "system", "http"):
        (directory / name).mkdir(exist_ok=True)
    for name in ("plan.json", "sample_manifest.redacted.json"):
        immutable(directory / "protocol" / name, {})
    immutable(
        directory / "system/provider_identity.json",
        {"model": "model", "fingerprint": "pinned"},
    )

    @contextmanager
    def db(write=False):
        with (
            closing(
                sqlite3.connect(directory / "system/ledger.sqlite", timeout=10)
            ) as c,
            c,
        ):
            c.execute(
                "CREATE TABLE IF NOT EXISTS records (id TEXT PRIMARY KEY,value TEXT NOT NULL)"
            )
            if write:
                c.execute("BEGIN IMMEDIATE")
            yield c

    control = SimpleNamespace(
        FD=directory,
        P=directory / "protocol",
        db=db,
        live=lambda: None,
        digest=lambda v: sha(canonical(v)),
        TARIFF={"USD": []},
        MODEL="model",
        TransportUnknown=ConnectionError,
        band=lambda t: 1,
        money=lambda ns, cur, band: float(band),
    )

    def rows():
        with db() as c:
            return [json.loads(v) for (v,) in c.execute("SELECT value FROM records")]

    control.rows = rows
    return control


BODY = {"model": "model", "messages": [], "max_tokens": 128}


class LedgerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.transport = Transport()
        self.ctx = coordinator(self.root, "study", transport=self.transport)
        self.rt = self.ctx.__enter__()
        self.addCleanup(self.close)
        self.control = fixture_control(self.rt.directory)
        self.body = BODY

    def close(self):
        self.ctx.__exit__(None, None, None)

    def send(self, ident, body=None, arm="B"):
        return payment.send_once(
            self.control, ident, "actor", body or self.body, {"arm": arm}
        )

    def rows(self):
        return self.control.rows()

    def restart(self):
        self.close()
        self.ctx = coordinator(self.root, "study", transport=self.transport)
        self.rt = self.ctx.__enter__()

    def test_one_send_for_concurrent_duplicate_and_unchanged_payload(self):
        with ThreadPoolExecutor(12) as pool:
            values = list(pool.map(self.send, ["same"] * 24))
        self.assertTrue(all(v == values[0] for v in values))
        self.assertEqual(self.transport.sent, ["same"])
        with self.assertRaises(ValueError):
            self.send("same", arm="D")
        with self.assertRaises(ValueError):
            self.send("same", {**self.body, "max_tokens": 127})
        self.assertEqual(self.rows()[0]["usage"]["total_tokens"], 5)

    def test_global_four_inflight_from_mixed_roles(self):
        barrier = threading.Barrier(4, timeout=10)
        self.transport.action = barrier.wait
        roles = ["actor", "grade", "plan", "review"] * 3

        def call(i):
            return payment.send_once(
                self.control, str(i), roles[i], self.body, {"arm": str(i % 3)}
            )

        with ThreadPoolExecutor(12) as pool:
            list(pool.map(call, range(12)))
        self.assertEqual(self.rt.peak["api"], 4)
        self.assertEqual(len(self.rows()), 12)

    def test_unacknowledged_disconnect_is_reserved_and_never_reissued(self):
        def lost():
            raise ConnectionError("lost acknowledgement")

        self.transport.action = lost
        with self.assertRaises(ConnectionError):
            self.send("missing")
        self.restart()
        with self.assertRaisesRegex(ConnectionError, "acknowledgement unknown"):
            self.send("missing")
        self.assertEqual(self.transport.sent, ["missing"])
        self.assertEqual(self.rows()[0]["status"], "reserved")
        self.transport.funds = 2
        with self.assertRaisesRegex(RuntimeError, "Insufficient funds"):
            self.send("next")
        self.assertEqual(len(self.rows()), 1)

    def test_durable_reply_reconciles_after_restart_once(self):
        with (
            patch.object(payment, "settle", side_effect=InterruptedError),
            self.assertRaises(InterruptedError),
        ):
            self.send("crash")
        self.restart()
        self.assertEqual(
            payment.reconcile(self.control), {"recovered": ["crash"], "unresolved": []}
        )
        self.send("crash")
        self.send("crash")
        (row,) = self.rows()
        self.assertEqual(
            (row["status"], row["cost_usd"], row["usage"]["total_tokens"]),
            ("ok", 1.0, 5),
        )
        self.assertEqual(self.transport.sent, ["crash"])
        self.assertIn("seconds", row)

    def test_orphaned_response_never_triggers_a_paid_request(self):
        immutable(
            self.rt.directory / "http/orphan.response.json", {"provider_receipt": True}
        )
        with self.assertRaisesRegex(ConnectionError, "without its reservation"):
            self.send("orphan")
        self.assertEqual(self.transport.sent, [])

    def test_open_unknowns_consume_global_slots(self):
        def fail():
            raise TimeoutError()

        self.transport.action = fail
        for i in range(4):
            with self.assertRaises(TimeoutError):
                self.send(str(i))
        self.restart()
        with self.assertRaisesRegex(ConnectionError, "all admission slots"):
            self.send("fifth")
        self.assertEqual(len(self.transport.sent), 4)
        self.assertEqual(len(payment.other_reservations(self.root / "different")), 4)

    def test_two_workers_cannot_overwrite_assets_or_cross_studies(self):
        p = self.rt.directory / "frozen" / "B.json"

        def write_arm(v):
            try:
                immutable(p, {"arm": v})
                return True
            except ValueError:
                return False

        with ThreadPoolExecutor(2) as pool:
            outcomes = list(pool.map(write_arm, ["B", "D"]))
        self.assertEqual(sum(outcomes), 1)
        self.assertEqual(read(p)["arm"], ("B", "D")[outcomes.index(True)])
        with self.assertRaisesRegex(RuntimeError, "coordinator"), sole_owner(self.root):
            self.fail("second owner entered")

    def test_tampered_response_rejected_and_explicit_rejection_cached(self):
        self.transport.code = 429
        self.send("known")
        self.assertEqual(self.rows()[0]["status"], "rejected")
        self.send("known")
        (self.rt.directory / "http/known.response.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "Damaged"):
            self.send("known")
        self.assertEqual(len(self.transport.sent), 1)

    def test_identity_mismatch_settled_and_stop_receipt(self):
        self.transport.fingerprint = "changed"
        with self.assertRaisesRegex(RuntimeError, "identity mismatch"):
            self.send("different")
        self.assertEqual(self.rows()[0]["status"], "identity_mismatch")
        self.assertTrue((self.rt.directory / "system/identity_stop.json").is_file())


def crash_worker(root, position):
    provider = Transport()
    with coordinator(root, "study", transport=provider) as rt:
        control = fixture_control(rt.directory)

        def dispatched():
            # Persist the fake provider's own count independently of the client.
            with (root / "sent.txt").open("a", encoding="utf8") as f:
                f.write("one\n")
                f.flush()
                os.fsync(f.fileno())
            if position == "unacknowledged":
                os._exit(73)

        provider.action = dispatched
        with patch.object(payment, "settle", side_effect=lambda *args: os._exit(73)):
            payment.send_once(control, "crash", "actor", BODY, {"arm": "B"})


class ProcessRecoveryTests(unittest.TestCase):
    def test_process_death_before_and_after_response_persistence(self):
        for position in ("unacknowledged", "received"):
            with self.subTest(position=position), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                child = subprocess.run(
                    [sys.executable, __file__, "--crash-worker", tmp, position],
                    check=False,
                )
                self.assertEqual(child.returncode, 73)
                provider = Transport()
                with coordinator(root, "study", transport=provider) as rt:
                    control = fixture_control(rt.directory)
                    records = payment.reconcile(control)
                    if position == "received":
                        self.assertEqual(records["recovered"], ["crash"])
                        payment.send_once(control, "crash", "actor", BODY, {"arm": "B"})
                        self.assertEqual(control.rows()[0]["usage"]["total_tokens"], 5)
                    else:
                        self.assertEqual(records["unresolved"], ["crash"])
                        with self.assertRaises(ConnectionError):
                            payment.send_once(
                                control, "crash", "actor", BODY, {"arm": "B"}
                            )
                    self.assertEqual(provider.sent, [])
                    self.assertEqual(
                        (root / "sent.txt").read_text(encoding="utf8").splitlines(),
                        ["one"],
                    )


class OrderingTests(unittest.IsolatedAsyncioTestCase):
    async def test_ordered_siblings_drain_on_failure(self):
        done = []

        async def one(i):
            if i == 0:
                await asyncio.sleep(0.005)
                raise ValueError("first")
            await asyncio.sleep(0.02)
            done.append(i)

        with self.assertRaisesRegex(ValueError, "first"):
            await ordered(range(6), one, 2)
        self.assertEqual(done, [1])

    async def test_common_router_preserves_calls_and_visible_text(self):
        from types import SimpleNamespace as Obj

        class Agent(PendingCallsFirst):
            def __init__(self):
                self.r = Obj(assets={}, last_choice={"finish_reason": "tool_calls"})
                self.batches = []

            async def _run_tools(self, state, calls):
                self.batches.append(calls)

        a = Agent()
        state = Obj(steps=[], raw_response="")
        calls = [{"id": "A"}, {"id": "B"}]
        self.assertTrue(await a.route(state, "visible final", calls))
        self.assertEqual(a.batches, [calls])
        self.assertEqual(state.raw_response, "visible final")
        a.r.last_choice["finish_reason"] = "stop"
        self.assertFalse(await a.route(state, "final", []))
        self.assertEqual(len(a.batches), 1)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--crash-worker":
        crash_worker(Path(sys.argv[2]), sys.argv[3])
    else:
        unittest.main()
