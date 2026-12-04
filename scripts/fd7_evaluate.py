"""Run frozen assets on held states, then the conditionally opened independent first attempts."""

import asyncio
from common import read
from fd4_tools import reader
from fd6_runner import EMPTY
from fd7_cases import begin
from fd7_learn import guard_events
from fd7_paths import ARMS, FD, P, digest, immutable, utc, live
from fd7_replay import reference, replay
from fd7_runner import run
from fd7_score import scored
from fd7_setup import materialize
from fd7_study import observed, trial, fixed_dispatch


def deployed(source, arm):
    if arm in ("O", "HT"):
        return EMPTY
    if arm == "HW":
        return {**EMPTY, "workflow": reference()}
    receipt = read(P / "asset_freeze.json")["deployment"][source][arm]
    q = read(FD / "frozen" / f"{source}-{arm}1.json")
    assert (
        q["sha256"] == receipt["sha256"] == digest(q["assets"])
        and q["accepted"] == receipt["accepted"]
    )
    return q["assets"]


def protected(rows):
    return all(z["guard_pass"] for z in rows)


async def transfer():
    live()
    if (FD / "system/transfer_end.json").exists():
        return
    # Initialize the shared, local-only tokenizer before any concurrent document getters.
    reader()
    lock = read(P / "asset_freeze.json")
    guards = {}
    for source in ("F04", "T07"):
        for a in ARMS:
            ids = source + "-" + a + "-frozen"
            rows = await guard_events(deployed(source, a), "held", ids)
            guards[source, a] = protected(rows)

    async def flow(c, a):
        ident = f"transfer-{c}-{a}"
        path = FD / "frozen" / (ident + ".json")
        if path.exists():
            return read(path)
        asset = deployed("F04", a)
        raw_path = FD / "replays" / (ident + ".json")
        if not raw_path.is_file():
            immutable(raw_path, await replay(begin(c), asset["workflow"], asset))
        rec = read(raw_path)
        ref = None
        disp = None
        if rec["batch_complete"]:
            ref = await trial(ident, c, a, "flow_transfer", asset)
            disp = fixed_dispatch(ref)
        return immutable(
            path,
            {
                "case": c,
                "arm": a,
                "family": "flow",
                "asset_sha256": digest(asset),
                "replay_sha256": digest(rec),
                "replay_pass": rec["batch_complete"],
                "actual": ref,
                "dispatch": disp,
                "execution": "real_Qwen_and_DeepSeek"
                if ref
                else "fixed_response_stopped",
                "normal_guard": guards.get(("F04", a), True),
            },
        )

    flows = []
    for c in ("F05", "N02"):
        flows.extend(
            await asyncio.gather(*(flow(c, a) for a in ("O", "B", "D", "R", "HW")))
        )

    async def info(c, a):
        ident = f"transfer-{c}-{a}"
        path = FD / "frozen" / (ident + ".json")
        if path.exists():
            return read(path)
        asset = deployed("T07", a)
        ref = await trial(
            ident,
            c,
            a,
            "success_transfer" if c == "F02" else "tool_transfer",
            asset,
            allow_prior=a in ("O", "HT"),
        )
        return immutable(
            path,
            {
                "case": c,
                "arm": a,
                "family": "success" if c == "F02" else "tool",
                "asset_sha256": digest(asset),
                "actual": ref,
                "execution": "exact_historical_FD6"
                if ref["stage"] == "fd6"
                else "real_Qwen_and_DeepSeek",
                "normal_guard": guards.get(("T07", a), True),
            },
        )

    for c in ("F03", "N01", "F02"):
        arms = ("O", "B", "D", "R", "HT") if c != "F02" else ("O", "B", "D", "R")
        # Local execution capacity is four. No method gets a different per-task budget.
        sem = asyncio.Semaphore(4)

        async def limited(a):
            async with sem:
                return await info(c, a)

        await asyncio.gather(*(limited(a) for a in arms))
    eligible = {}
    for a in ARMS:
        asset = deployed("F04", a)
        eligible[a] = [
            z["case"]
            for z in flows
            if z["arm"] == a
            and z["normal_guard"]
            and z["replay_pass"]
            and z["actual"]
            and z["dispatch"]["batch_complete"]
            and observed(z["actual"])["ordinary_visible"]
            and asset["workflow"]
        ]
    immutable(
        FD / "system/transfer_end.json",
        {
            "utc": utc(),
            "frozen_assets_sha256": digest(lock),
            "qualifying_held_cases": eligible,
            "new_gate": any(eligible.values()),
        },
    )


async def evaluate():
    live()
    end = read(FD / "system/transfer_end.json")
    cases = read(P / "sample_manifest.redacted.json")["cases"]
    seal = FD / "system/first_answers.json"
    if not end["new_gate"]:
        if not seal.exists():
            immutable(
                seal,
                {
                    "utc": utc(),
                    "started": False,
                    "reason": "No repeat-1 autonomous flow deployment met the full source, held, visible-completion and protection gate.",
                    "runs": {},
                },
            )
        return
    materialize()
    reader()
    sem = asyncio.Semaphore(4)

    async def question(c):
        async with sem:
            for a in c["order"]:
                await run(
                    "new-" + c["case"] + "-" + a,
                    c["case"],
                    a,
                    "new",
                    deployed("F04", a),
                )

    if not seal.exists():
        await asyncio.gather(*(question(c) for c in cases))
        runs = {
            c["case"] + "-" + a: digest(
                read(FD / "runs" / ("new-" + c["case"] + "-" + a + ".json"))
            )
            for c in cases
            for a in c["order"]
        }
        immutable(
            seal,
            {
                "utc": utc(),
                "started": True,
                "runs": runs,
                "source_freeze": end["frozen_assets_sha256"],
            },
        )
    for c in cases:
        await asyncio.gather(
            *(
                scored(read(FD / "runs" / ("new-" + c["case"] + "-" + a + ".json")))
                for a in c["order"]
            )
        )


if __name__ == "__main__":
    import sys

    asyncio.run(transfer() if "transfer" in sys.argv else evaluate())
