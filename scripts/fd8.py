"""FD8 driver. A single ledger and one OS-locked coordinator cover all model roles."""

import argparse
import asyncio
import json
import time

from experiment_runtime.scheduler import coordinator, immutable, ordered
from fd8_common import (
    FD,
    LOCAL,
    ROOT,
    P,
    R,
    filehash,
    init,
    lock,
    read,
    time_lock,
    utc,
)
from parallel_experiment import STUDIES, activate_host


def check_plan():
    p = read(P / "plan.json")
    assert filehash(P / "plan.json") == filehash(FD / "protocol/plan.json")
    for n, h in p["inputs"].items():
        if filehash(P / n) != h:
            raise ValueError("Changed preregistration: " + n)
    assert (
        filehash(FD / "reviewer/witnesses.json")
        == read(P / "review.lock.json")["oracle_sha256"]
    )


def provider():
    from fd6_runner import search_schema
    from fd7_control import account, call, payload, session

    if (FD / "system/format.json").is_file():
        return
    with session() as s:
        assert account(s)
    q = [
        {
            "role": "user",
            "content": "Synthetic interface fixture. Call search for the founding year of a fictional museum. Use a tool first.",
        }
    ]
    first = call(
        "preflight-1", "format", payload(q, [search_schema()]), phase="preflight"
    )
    m = first["choices"][0]["message"]
    calls = m["tool_calls"]
    assert calls and all(x["function"]["name"] == "search" for x in calls)
    q.append(
        {
            k: v
            for k, v in m.items()
            if k in ("role", "content", "reasoning_content", "tool_calls")
        }
    )
    q.extend(
        {
            "role": "tool",
            "tool_call_id": x["id"],
            "content": "Synthetic fixture: the year is 1987.",
        }
        for x in calls
    )
    q.append(
        {"role": "user", "content": "Return a JSON object with integer field year."}
    )
    last = call("preflight-2", "format", payload(q, json_mode=True), phase="preflight")
    assert json.loads(last["choices"][0]["message"]["content"])["year"] == 1987
    time_lock(
        FD / "system/format.json",
        {
            "model": last["model"],
            "fingerprint": last["system_fingerprint"],
            "json": True,
            "roundtrip": True,
        },
    )


async def run_phase(action, rt):
    from fd4_tools import reader
    from fd7_paths import initialize
    from fd7_preflight import sandbox
    from fd8_runner import run

    initialize()
    check_plan()
    if action == "offline":
        from fd8_offline import offline

        offline()
        return
    if not (R / "offline_seal.json").is_file():
        raise RuntimeError("Missing offline seal")
    guards = read(FD / "system/common-router.json")["guards"]
    assert len(guards) == 24 and all(x["same_as_reference"] for x in guards)
    if not (FD / "system/sandbox.json").exists():
        sandbox()
    reader()
    engine_files = [
        ROOT / "scripts" / n for n in ("fd8_runner.py", "fd8.py", "fd8_common.py")
    ]
    immutable(
        FD / "system/actor-engine.json",
        {p.name: filehash(p) for p in engine_files}
        | {"overlay": filehash(ROOT / "patches/runtime/parallel-host.patch")},
    )
    if action == "preflight":
        return
    tested = read(FD / "system/fd8-tests.json")
    if not tested["passed"]:
        raise RuntimeError("FD8 engineering checks required")
    import fd7_control
    from experiment_runtime.payment import reconcile

    pending = reconcile(fd7_control)
    if pending["unresolved"]:
        raise RuntimeError("Unsettled requests require provider accounting")
    provider()
    t0 = time.monotonic()
    start = utc()

    async def group(items, func):
        return await ordered(items, func, rt.independent)

    try:
        if action == "local":

            async def one(c):
                for a in read(P / "local_plan.json")["arms"]:
                    await run(c, a, "local")

            await group(read(P / "local_plan.json")["cases"], one)
            seal(
                "local",
                [
                    ("local", c, a)
                    for c in read(P / "local_plan.json")["cases"]
                    for a in read(P / "local_plan.json")["arms"]
                ],
            )
        elif action in ("core", "reserve"):
            from experiment_runtime.service import scalar_service
            from fd7_search import calibrate

            if not (FD / "system/local-seal.json").exists():
                raise RuntimeError("Local trajectories must precede fresh tasks")
            if (
                action == "reserve"
                and not read(FD / "system/reserve-gate.json")["open"]
            ):
                return
            cases = [
                c for c in read(P / "new_queue.json")["cases"] if c["cohort"] == action
            ]
            async with scalar_service():
                await calibrate()

                old = read(LOCAL / "fd4/retrievals/cal-1.json")
                assert read(FD / "receipts/calibration.json")["text"] == old["tool_str"]

                async def one(c):
                    for a in c["order"]:
                        await run(c["case"], a, action)

                await group(cases, one)
            seal(action, [(action, c["case"], a) for c in cases for a in c["order"]])
        elif action in (
            "grade-local",
            "grade-core",
            "grade-reserve",
            "gate",
            "bundle",
            "grade-bundle",
        ):
            from fd8_evaluate import evaluate

            await evaluate(action, rt)
    finally:
        lock(
            FD / "system" / ("runtime-" + str(time.time_ns()) + ".json"),
            {
                "action": action,
                "start": start,
                "end": utc(),
                "wall_seconds": time.monotonic() - t0,
                "peak": dict(rt.peak),
                "events": rt.events,
                "clock": "system monotonic; timestamps within this process",
            },
        )


def seal(phase, jobs):

    proofs = {
        f"{p}-{c}-{a}": filehash(FD / "runs" / (f"{p}-{c}-{a}.json"))
        for p, c, a in jobs
    }
    time_lock(FD / "system" / (phase + "-seal.json"), {"runs": proofs})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=[
            "integrity",
            "sample",
            "history",
            "review-candidates",
            "freeze",
            "offline",
            "preflight",
            "local",
            "grade-local",
            "bundle",
            "grade-bundle",
            "core",
            "gate",
            "reserve",
            "grade-core",
            "grade-reserve",
            "report",
            "verify",
        ],
    )
    a = parser.parse_args().action
    init()
    if a in ("report", "verify"):
        from fd8_report import report, verify

        return (report if a == "report" else verify)()
    if a in ("integrity", "sample"):
        from fd8_setup import integrity, selection

        return (integrity if a == "integrity" else selection)()
    if a == "history":
        from fd8_history import collect

        return collect()
    if a == "review-candidates":
        from fd8_witness import prepare_review

        return prepare_review()
    if a == "freeze":
        from fd8_plan import freeze

        return freeze()
    with coordinator(STUDIES, "fd8") as rt:
        activate_host(rt.directory)
        asyncio.run(run_phase(a, rt))


if __name__ == "__main__":
    main()
