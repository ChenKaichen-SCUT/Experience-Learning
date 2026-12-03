"""Assets are sealed before held historical forks or the first new question is opened."""

import asyncio

from fd6_paths import FD, TRANSFER, P, digest, immutable, read, utc
from fd6_runner import EMPTY, run
from fd6_score import scored


def frozen():
    lock = read(P / "asset_freeze.json")
    if lock.get("state") != "frozen":
        raise RuntimeError("Source asset qualification is still pending")
    assets = {"O": EMPTY, "P": EMPTY, "H": EMPTY}
    for a in "ABC":
        asset = read(FD / "final_assets" / (a + "-deployment.json"))
        assert digest(asset) == lock["arm_sha256"][a]
        assets[a] = asset
    return assets


async def transfer():
    assets = frozen()
    for c in TRANSFER:
        arms = "OABCPH" if c == "F03" else "OABC"
        values = await asyncio.gather(
            *(run("transfer-" + c + "-" + a, c, a, "transfer", assets[a]) for a in arms)
        )
        await asyncio.gather(*(scored(v) for v in values))
    p = FD / "system/transfer_end.json"
    if not p.exists():
        immutable(p, {"utc": utc()})


async def evaluate():
    assets = frozen()
    if not (FD / "system/transfer_end.json").exists():
        raise ValueError("Historical migration first")
    arms = "OABCPH" if any(assets[a]["tools"] for a in "BC") else "OABC"
    cases = read(P / "sample_manifest.redacted.json")["cases"]

    async def one(c):
        for a in c["order"]:
            if a in arms:
                await run("new-" + c["case"] + "-" + a, c["case"], a, "new", assets[a])

    async def cohort(cs):
        await asyncio.gather(*(one(c) for c in cs))
        return {
            c["case"] + "-" + a: digest(
                read(FD / "runs" / ("new-" + c["case"] + "-" + a + ".json"))
            )
            for c in cs
            for a in arms
        }

    async def grade(c, a):
        return await scored(
            read(FD / "runs" / ("new-" + c["case"] + "-" + a + ".json"))
        )

    hashes = await cohort(cases[:4])
    immutable(FD / "system/core_first_answers.json", hashes)
    # Only the O judge flags leave the sealed core to decide the preregistered extension.
    oscores = await asyncio.gather(*(grade(c, "O") for c in cases[:4]))
    reserve = not any(g["correct"] is False for g in oscores)
    immutable(
        FD / "system/reserve_gate.json",
        {
            "triggered": reserve,
            "core": digest(hashes),
            "O_true_failures": sum(g["correct"] is False for g in oscores),
        },
    )
    selected = cases[:4]
    if reserve:
        hashes.update(await cohort(cases[4:]))
        selected = cases
    immutable(FD / "system/new_first_answers.json", hashes)
    for c in selected:
        await asyncio.gather(*(grade(c, a) for a in arms))
    return hashes


if __name__ == "__main__":
    import sys

    asyncio.run(transfer() if sys.argv[1] == "transfer" else evaluate())
