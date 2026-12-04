"""Execute the installed host against authenticated FD7 receipts, with no network transport."""

import argparse
import asyncio
import json
import shutil
import sqlite3
import time
from collections import Counter
from contextlib import ExitStack, asynccontextmanager, closing, nullcontext
from contextvars import ContextVar
from datetime import datetime
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import LOCAL, ROOT, canonical, read, sha
from experiment_runtime.scheduler import (
    coordinator,
    immutable,
    ordered,
)
from parallel_experiment import activate_host

ARCHIVE = LOCAL / "fd7"
PUBLIC = ROOT / "reports/fd7"
PROTOCOL = ROOT / "protocol/fd7"
SLOT = ContextVar("own_candidate")


class NoHistoricalContinuation(Exception):
    """The common repair dispatched a call that the archived host had dropped."""


def digest(value):
    return sha(canonical(value))


class Archive:
    def __init__(self, scale):
        self.scale = scale
        uri = (ARCHIVE / "system/ledger.sqlite").as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            self.rows = {
                r["id"]: r
                for (v,) in db.execute("SELECT value FROM records")
                for r in [json.loads(v)]
            }
        self.calls = Counter()

    def open(self):
        return nullcontext(None)

    def balance(self, connection):
        return {"USD": 10000}  # Offline admission only, no provider connection exists.

    def start(self, ident):
        return self.rows[ident]["start_utc"]

    def exchange(self, connection, ident, raw):
        row = self.rows[ident]
        req = (ARCHIVE / "http" / (ident + ".request.json")).read_bytes()
        out = (ARCHIVE / "http" / (ident + ".response.json")).read_bytes()
        if (
            raw != req
            or sha(req) != row["request_sha256"]
            or sha(out) != row["response_sha256"]
        ):
            raise ValueError("Archive request or response hash differs: " + ident)
        self.calls[ident] += 1
        delay = datetime.fromisoformat(row["end_utc"]) - datetime.fromisoformat(
            row["start_utc"]
        )
        time.sleep(delay.total_seconds() * self.scale)
        return {
            "http_status": row["http_status"],
            "data": json.loads(out),
            "provider_request_sha256": row["provider_request_sha256"],
            "observed_utc": row["end_utc"],
        }


def seed(rt):
    from fd7_paths import initialize

    initialize()
    for folder in ("cases", "guards"):
        shutil.copytree(ARCHIVE / folder, rt.directory / folder, dirs_exist_ok=True)
    shutil.copytree(
        PROTOCOL / "prompts", rt.directory / "protocol/prompts", dirs_exist_ok=True
    )
    for name in (
        "plan.json",
        "cases.lock.json",
        "sample_manifest.redacted.json",
        "sources.lock.json",
    ):
        shutil.copyfile(PROTOCOL / name, rt.directory / "protocol" / name)
    for f in (ARCHIVE / "scoring").glob("*.gold.json"):
        shutil.copyfile(f, rt.directory / "scoring" / f.name)
    for n in ("ready", "format", "provider_identity", "sandbox"):
        shutil.copyfile(
            ARCHIVE / "system" / (n + ".json"), rt.directory / "system" / (n + ".json")
        )


async def guard_check(rt):
    from fd7_replay import start

    await start()
    rows = read(rt.directory / "replays/calibration.json")
    old = {(r["arm"], r["id"]): r for r in read(ARCHIVE / "replays/calibration.json")}
    fields = (
        "provider_sha256",
        "prefix_sha256",
        "effective_input_sha256",
        "menus_sha256",
        "prior_operations",
        "prior_turns",
        "pending",
        "expected",
        "dispatcher",
        "dispatched",
        "matched",
        "replies",
        "budget_denials",
        "next_decision",
        "visible_terminal",
        "termination",
        "technical",
        "batch_complete",
    )
    summary = []
    for r in rows:
        original, reference = old["O", r["id"]], old["HW", r["id"]]
        assert all(r[k] == reference[k] for k in fields), r["id"]
        assert original["provider_sha256"] == r["provider_sha256"]
        summary.append(
            {
                "id": r["id"],
                "pending": r["pending"],
                "old_dispatches": original["dispatched"],
                "common_dispatches": r["dispatched"],
                "matched": r["matched"],
                "same_as_reference": True,
            }
        )
    assert len(summary) == 24
    return summary


@asynccontextmanager
async def no_connection():
    yield None


def archived_traces(stack, rt):
    """Run the real host loop and grader. Supply only the receipt for its next authorized operation."""
    import fd7_runner as runner
    from fd6_runner import EMPTY
    from fd7_score import scored

    original = runner.Run.operate
    baseline = {}

    async def replay_operation(run, name, args, tool_id, seen):
        ident = run.id + f"-u{run.used + 1:02d}"
        op_path = ARCHIVE / "ops" / (ident + ".json")
        if not op_path.is_file():
            raise NoHistoricalContinuation(ident)
        op = read(op_path)
        receipt = read(ARCHIVE / "receipts" / (ident + ".json"))
        if (
            op["run"] != run.id
            or digest(receipt) != op["receipt_sha256"]
            or receipt["request"]
            != {
                "name": name,
                "args": args,
                "call_id": tool_id,
                "seen_sha256": digest(sorted(seen)),
            }
        ):
            raise ValueError(
                "Tool identity, prefix, document access or receipt mismatch: " + ident
            )

        async def deliver():
            await asyncio.sleep(op["seconds"] * rt.transport.scale)
            immutable(rt.directory / "receipts" / (ident + ".json"), receipt)
            return await original(run, name, args, tool_id, seen)

        return await rt.scalar(ident, deliver) if name == "search" else await deliver()

    stack.enter_context(patch.object(runner.Run, "operate", replay_operation))
    stack.enter_context(patch.object(runner, "client", no_connection))

    async def trial(ident, case, arm, phase, asset=None, allow_prior=False):
        truth = read(ARCHIVE / "runs" / (ident + ".json"))
        assert truth["assets_sha256"] == digest(asset or EMPTY)
        result = await runner.run(ident, case, arm, phase, asset)
        fields = (
            "base_sha256",
            "assets_sha256",
            "prior_turns",
            "prior_operations",
            "turns",
            "operations",
            "decisions",
            "ops",
            "denials",
            "final",
            "upstream",
            "fault",
            "status",
            "official_status",
        )
        for k in fields:
            if result[k] != truth[k]:
                raise ValueError("Historical trajectory differs: " + ident + " / " + k)
        grade = await scored(result)
        expected = read(ARCHIVE / "scoring" / (ident + ".verified.json"))
        assert grade["trajectory_sha256"] == digest(result) and expected[
            "trajectory_sha256"
        ] == digest(truth)
        assert {k: v for k, v in grade.items() if k != "trajectory_sha256"} == {
            k: v for k, v in expected.items() if k != "trajectory_sha256"
        }, ident
        baseline[ident] = digest(
            [
                [result[k] for k in fields],
                {k: v for k, v in grade.items() if k != "trajectory_sha256"},
            ]
        )
        # Historical learning prompts used the FD7 stage tag. Limit that tag to this evaluator.
        return {
            "stage": "fd7",
            "run": ident,
            "case": case,
            "arm": arm,
            "trajectory_sha256": digest(result),
            "grade_sha256": digest(grade),
        }

    return trial, baseline


async def replay_learning(stack, rt, trial, *, cohort=False):
    import fd7_learn as learner

    infer = learner.inference
    native_candidate = learner.candidate
    history = ARCHIVE / "learning"
    for name in ("baseline-T07", "baseline-T02"):
        shutil.copyfile(
            ARCHIVE / "frozen" / (name + ".json"),
            rt.directory / "frozen" / (name + ".json"),
        )

    async def inference(ident, case, arm, kind, msgs):
        SLOT.set(ident)
        return await infer(ident, case, arm, kind, msgs)

    async def inspect(pl, packet, case):
        ident = SLOT.get()
        assert (
            pl == read(history / (ident + ".plan.json")) and case == ident.split("-")[0]
        )
        return read(history / (ident + ".observation.json"))

    def assembly(empty, changes, arm, case):
        ident = SLOT.get()
        truth = read(history / (ident + ".tests.json"))
        proposal = read(history / (ident + ".proposal.json"))
        assert (
            changes == proposal["changes"]
            and digest(proposal)
            == read(history / (ident + ".pretest.json"))["proposal_sha256"]
            and ident.startswith(case + "-" + arm)
            and empty == learner.EMPTY
        )
        error = truth["validation_error"]
        if error:
            typ, _, msg = error.partition(": ")
            if typ == "KeyError":
                import ast

                raise KeyError(ast.literal_eval(msg))
            if typ == "ValueError":
                raise ValueError(msg)
            raise RuntimeError("Unrecognized archived assembly exception")
        return truth["asset"], [], truth["checks"]

    async def candidate(ident, case, arm, proposal):
        # Replay the source/normal evaluator verdicts used in the original learner context.
        # The new common dispatcher is independently executed against all 24 fixed inputs.
        for suffix in ("-source", "-development"):
            src = ARCHIVE / "replays" / (ident + suffix + ".json")
            if src.exists():
                shutil.copyfile(src, rt.directory / "replays" / src.name)
        tests = await native_candidate(ident, case, arm, proposal)
        truth = read(history / (ident + ".tests.json"))
        assert learner.test_summary(tests) == learner.test_summary(truth), ident
        assert digest(tests["asset"]) == digest(truth["asset"])
        return tests

    def visibility(ref):
        ident = SLOT.get()
        assert ref["run"] == ident + "-source"
        return read(history / (ident + ".tests.json"))["source_field_location"]

    for key, value in (
        ("inference", inference),
        ("assemble", assembly),
        ("inspect_source", inspect),
        ("candidate", candidate),
        ("trial", trial),
        ("source_visibility", visibility),
    ):
        stack.enter_context(patch.object(learner, key, value))
    if cohort:
        order = read(PROTOCOL / "plan.json")["orders"]["T07"][0]
        await rt.session_group(order, lambda a: learner.session("T07", 1, a))
    else:
        await learner.learn()
    seals = {}
    for p in (rt.directory / "frozen").glob("*.json"):
        if p.name.startswith("baseline"):
            continue
        rec = read(p)
        assert rec == read(ARCHIVE / "frozen" / p.name)
        seals[p.stem] = digest(rec)
    assert len(seals) == (3 if cohort else 12)
    assert len(list((rt.directory / "learning").glob("*.outcome.json"))) == (
        3 if cohort else 25
    )
    return seals


def overlap_metrics(rt):
    events = []
    for i, (lane, ident, _queued, start, end) in enumerate(rt.events):
        events.extend([(start, 1, i, lane, ident), (end, -1, i, lane, ident)])
    active = {}
    last = 0
    mixed = grading = 0.0
    for when, change, i, lane, ident in sorted(events):
        http = [key for cat, key in active.values() if cat == "api"]
        if http and any(cat == "search" for cat, _ in active.values()):
            mixed += when - last
        for cat, rid in active.values():
            if cat == "grade" and any(
                rt.transport.rows[h].get("run") != rid for h in http
            ):
                grading += when - last
                break
        if change == 1:
            active[i] = (lane, ident)
        else:
            del active[i]
        last = when
    return {
        "api_with_search_s": round(mixed, 4),
        "grade_with_different_run_http_s": round(grading, 4),
    }


async def suite(rt, mode):
    import fd7_control as control

    seed(rt)
    if mode in ("learning", "cohort", "transfer", "recovery"):
        from fd4_tools import reader

        reader()
    clock = time.monotonic()
    with ExitStack() as stack:
        trial, verified = archived_traces(stack, rt)
        seals = {}
        guards = []
        missing = {}
        recovery = {}
        if mode == "guards":
            guards = await guard_check(rt)
        elif mode == "learning":
            # Exactly reproduce the archived method for the serial/parallel scheduling comparison.
            # Production never loads this historical router. Validate the common default separately.
            import fd7_runner as runner

            native_agent = runner.Agent

            class HistoricalAgent(native_agent):
                async def route(self, state, text, calls):
                    if self.r.assets["workflow"]:
                        return await runner.OriginalAgent.route(
                            self, state, text, calls
                        )
                    return False

            stack.enter_context(patch.object(runner, "Agent", HistoricalAgent))
            seals = await replay_learning(stack, rt, trial)
        elif mode == "cohort":
            seals = await replay_learning(stack, rt, trial, cohort=True)
        elif mode == "pair":
            stem = "F04-R2-s1"
            asset = read(ARCHIVE / "learning" / (stem + ".tests.json"))["asset"]
            await rt.pair(
                lambda: trial(stem + "-future-O", "F04F", "O", "future_control"),
                lambda: trial(stem + "-future", "F04F", "R", "future_candidate", asset),
            )
        elif mode == "common-pairs":

            async def attempt(ident, arm, phase, asset=None):
                try:
                    return await trial(ident, "F04F", arm, phase, asset)
                except NoHistoricalContinuation as err:
                    missing[ident] = str(err)
                    return None

            for f in sorted((ARCHIVE / "learning").glob("*.tests.json")):
                record = read(f)
                if not record.get("future_refs"):
                    continue
                stem = f.name.split(".")[0]
                arm = stem.split("-")[1][0]
                await rt.pair(
                    partial(attempt, stem + "-future-O", "O", "future_control"),
                    partial(
                        attempt,
                        stem + "-future",
                        arm,
                        "future_candidate",
                        record["asset"],
                    ),
                )
        elif mode == "transfer":
            from fd6_runner import EMPTY

            async def one(item):
                c, arm = item
                ident = f"transfer-{c}-{arm}"
                asset = (
                    EMPTY
                    if arm == "O"
                    else read(ARCHIVE / "frozen" / f"T07-{arm}1.json")["assets"]
                )
                return await trial(
                    ident,
                    c,
                    arm,
                    "success_transfer" if c == "F02" else "tool_transfer",
                    asset,
                )

            # Authenticated paid branches only; no historical substitutions enter these counts.
            jobs = [
                (c, arm)
                for arm in ("O", "B", "D", "R")
                for c in ("F03", "N01", "F02")
                if (ARCHIVE / "runs" / f"transfer-{c}-{arm}.json").is_file()
            ]
            await ordered(jobs, one, rt.independent)
        elif mode == "recovery":
            import fd7_runner as runner

            class Interrupted(BaseException):
                pass

            original_op = runner.Run.operate

            async def interrupt(run, name, args, ident, seen):
                if run.arm == "R":
                    await original_op(run, name, args, ident, seen)
                raise Interrupted()

            async def attempt(arm):
                ident = "transfer-F03-" + arm
                asset = read(ARCHIVE / "frozen" / f"T07-{arm}1.json")["assets"]
                return await trial(ident, "F03", arm, "tool_transfer", asset)

            with patch.object(runner.Run, "operate", interrupt):
                interrupted = await asyncio.gather(
                    *(attempt(a) for a in "BDR"), return_exceptions=True
                )
                assert all(isinstance(x, Interrupted) for x in interrupted)
            before = dict(rt.transport.calls)
            assert (
                len(before) == 3
                and len(list((rt.directory / "receipts").glob("*.json"))) == 1
            )
            await ordered("BDR", attempt, rt.independent)
            assert all(rt.transport.calls[k] == v == 1 for k, v in before.items())
            recovery = {
                "interrupted_after_first_provider_reply": sorted(before),
                "persisted_tool_receipts_before_resume": 1,
                "duplicate_model_dispatches_after_resume": sum(
                    rt.transport.calls[k] - v for k, v in before.items()
                ),
            }
        else:
            raise ValueError(mode)
    duration = time.monotonic() - clock
    rows = control.rows()
    for r in rows:
        orig = rt.transport.rows[r["id"]]
        assert r["status"] == orig["status"] == "ok"
        for k in (
            "request_sha256",
            "response_sha256",
            "usage",
            "cost_usd",
            "cost_cny",
            "cost_interval_usd",
            "kind",
        ):
            assert r[k] == orig[k], (r["id"], k)
        assert all(r.get(k) == orig.get(k) for k in ("run", "arm", "case", "phase"))
    assert all(v == 1 for v in rt.transport.calls.values()) and len(rows) == len(
        rt.transport.calls
    )
    op_count = sum(
        len(read(rt.directory / "runs" / (ident + ".json"))["ops"])
        for ident in verified
    )
    return {
        "mode": mode,
        "delay_scale": rt.transport.scale,
        "session_limit": rt.sessions,
        "api_limit": rt.api_limit,
        "wall_seconds": round(duration, 4),
        "peak": dict(rt.peak),
        "overlap": overlap_metrics(rt),
        "paid_requests": 0,
        "charged": 0,
        "archive_http": len(rows),
        "simulated_provider_tokens": sum(r["usage"]["total_tokens"] for r in rows),
        "verified_operations": op_count,
        "verified_trajectories": verified,
        "session_asset_hashes": seals,
        "ledger_semantics_sha256": digest(
            sorted(
                (
                    r["id"],
                    r["request_sha256"],
                    r["response_sha256"],
                    r["usage"],
                    r["cost_usd"],
                    r["cost_interval_usd"],
                )
                for r in rows
            )
        ),
        "unobserved_suffixes": missing,
        "recovery": recovery,
        "guards": guards,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode",
        choices=[
            "guards",
            "pair",
            "common-pairs",
            "learning",
            "cohort",
            "transfer",
            "recovery",
        ],
    )
    parser.add_argument("--serial", action="store_true")
    parser.add_argument("--scale", type=float, default=0)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 0 <= args.scale <= 1:
        parser.error("--scale must be between zero and one")
    base = LOCAL / "runtime_audit"
    base.mkdir(exist_ok=True)
    with (
        TemporaryDirectory(dir=base, prefix="replay-") as temp,
        coordinator(
            Path(temp), "offline", transport=Archive(args.scale), serial=args.serial
        ) as rt,
    ):
        activate_host(rt.directory)
        result = asyncio.run(suite(rt, args.mode))
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf8",
        newline="\n",
    )
    print(
        args.mode,
        "wall s",
        result["wall_seconds"],
        "historical HTTP",
        result["archive_http"],
        "peak",
        result["peak"],
    )


if __name__ == "__main__":
    main()
