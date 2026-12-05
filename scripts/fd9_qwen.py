"""Local migration. No paid-study command is dispatched by this coordinator."""

import argparse
import asyncio

from fd9_qwen_common import (
    P,
    WORK,
    dump,
    filehash,
    hardware,
    hermetic,
    historical,
    host,
    read,
    release,
    setup,
    slots,
    utc,
    verified_freeze,
)
from fd9_qwen_model import default_config, serve
from fd9_qwen_protocol import check, freeze
from fd9_qwen_retrieval import service


def selected():
    p = WORK / "system/selected-profile.json"
    v = read(p)
    return v["config"], v["label"]


def select_profile():
    cfg = default_config(25, 32768, "q8_0") | {"retrieval_mode": "host_weights"}
    result = sorted((WORK / "system").glob("placement-host-weight-shared-*.json"))
    assert (
        result
        and read(result[-1]).get("exact_search_wire")
        and read(result[-1])["config"] == cfg
    )
    h = read(WORK / "system/expansion-headroom.json")
    assert h["resident_context"] == cfg["context"]
    return dump(
        WORK / "system/selected-profile.json",
        {
            "label": "stable32",
            "config": cfg,
            "basis": "Measured scalar equivalence of host-stored CUDA embedding weights and shared Q8 KV generation throughput; measured system commit below the incremental 65,536-token KV footprint at this placement.",
            "placement_receipt": result[-1].name,
            "placement_sha256": filehash(result[-1]),
        },
    )


async def evaluate(b, rt):
    from experiment_runtime.scheduler import ordered
    from fd6_search import client
    from fd9_qwen_actor import actor

    verified_freeze()
    release()
    grades = read(WORK / "system/grader-calibration.json")
    assert len(grades) == 8
    order = {}
    for x in slots():
        order.setdefault(x["case"], []).append(x["arm"])
    gate = asyncio.Lock()

    async def one(item):
        c, arms = item
        q = read(WORK / "cases" / (c + ".input.json"))["question"]
        async with client() as connection:
            for a in arms:
                await actor(b, c, a, q, connection, gate)

    await ordered(order.items(), one, read(P / "model.lock.json")["task_pipeline"])
    maps = {
        f"qwen-{s['case']}-{s['arm']}": filehash(
            WORK / "runs" / f"qwen-{s['case']}-{s['arm']}.json"
        )
        for s in slots()
    }
    assert len(maps) == 96
    target = WORK / "system/first-answers-sealed.json"
    dump(
        target,
        {
            "utc": read(target)["utc"] if target.exists() else utc(),
            "asset_freeze_sha256": filehash(P / "asset_freeze.json"),
            "runs": maps,
        },
    )


def phase(action, b, rt):
    from fd9_qwen_learn import reflect, curate, freeze_assets

    if action == "reflect-remaining":
        reflect(b)
    elif action == "curate":
        curate(b)
    elif action == "freeze-assets":
        freeze_assets(b)
    elif action == "grade-calibration":
        from fd9_qwen_score import calibrate

        calibrate(b)
    elif action == "grade-new":
        from fd9_qwen_score import grade

        release(answers=True)
        maps = read(WORK / "system/first-answers-sealed.json")["runs"]
        for name, h in maps.items():
            path = WORK / "runs" / (name + ".json")
            assert filehash(path) == h
            grade(b, read(path))
            print("graded", name, flush=True)
        dump(
            WORK / "system/validation-grades.json",
            {i: filehash(WORK / "scoring" / (i + ".verified.json")) for i in maps},
        )
    elif action == "analyze":
        from fd9_qwen_analysis import analyze

        analyze(b)
    else:
        raise ValueError(action)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=(
            "inspect-hardware",
            "install-local",
            "import-source90",
            "retrieve-original",
            "retrieve-cpu",
            "retrieve-host-weights",
            "measure-placements",
            "select-profile",
            "preflight",
            "check-actor",
            "freeze-plan",
            "reflect-remaining",
            "curate",
            "freeze-assets",
            "grade-calibration",
            "evaluate",
            "grade-new",
            "analyze",
            "report",
            "verify",
            "seal",
            "continue",
        ),
    )
    x = parser.parse_args().action
    if x == "install-local":
        from fd9_qwen_install import install

        return install()
    if x == "verify":
        from fd9_qwen_release import verify

        return verify()
    setup()
    hermetic()
    if x == "inspect-hardware":
        p = WORK / "system/hardware-initial.json"
        return read(p) if p.exists() else dump(p, hardware())
    if x in ("report", "seal"):
        from fd9_qwen_release import seal, report

        return seal() if x == "seal" else report()
    with host() as rt:
        from fd9_qwen_telemetry import monitor

        if x == "import-source90":
            return historical()
        if x == "select-profile":
            return select_profile()
        if x == "measure-placements":
            from fd9_qwen_probe import measured_profiles

            return asyncio.run(measured_profiles())
        if x.startswith("retrieve-"):
            from fd9_qwen_retrieval import bench

            return asyncio.run(
                bench(cpu=x == "retrieve-cpu", storage=x == "retrieve-host-weights")
            )
        cfg, label = selected()
        if x == "preflight":
            from fd9_qwen_engineering import suite, control_loop_check

            with monitor("preflight"):
                asyncio.run(suite(cfg, label))
                return asyncio.run(control_loop_check(cfg, label))
        if x == "check-actor":
            from fd9_qwen_engineering import control_loop_check

            with monitor("check-actor"):
                return asyncio.run(control_loop_check(cfg, label))
        if x == "freeze-plan":
            return freeze(label, cfg)
        model = check()
        assert model["config"] == cfg
        actions = (
            (
                "reflect-remaining",
                "curate",
                "freeze-assets",
                "grade-calibration",
                "evaluate",
                "grade-new",
                "analyze",
            )
            if x == "continue"
            else (x,)
        )
        for action in actions:
            marker = {
                "reflect-remaining": WORK / "learning/qwen-reflect-S21-r1.json",
                "curate": WORK / "learning/curated.json",
                "freeze-assets": P / "asset_freeze.json",
                "grade-calibration": WORK / "system/grader-calibration.json",
                "evaluate": WORK / "system/first-answers-sealed.json",
                "grade-new": WORK / "system/validation-grades.json",
                "analyze": WORK / "reviewer/analysis-seal.json",
            }[action]
            if marker.is_file():
                continue
            with monitor(action):
                if action == "evaluate":

                    async def with_retriever():
                        async with service(
                            storage=cfg.get("retrieval_mode") == "host_weights"
                        ):
                            with serve(cfg, action) as (b, identity):
                                assert (
                                    identity["template_sha256"]
                                    == model["template_sha256"]
                                    and identity["actual_slot_context"]
                                    == model["n_ctx_per_slot"]
                                )
                                await evaluate(b, rt)

                    asyncio.run(with_retriever())
                else:
                    with serve(cfg, action) as (b, identity):
                        assert (
                            identity["template_sha256"] == model["template_sha256"]
                            and identity["actual_slot_context"]
                            == model["n_ctx_per_slot"]
                        )
                        phase(action, b, rt)
            print("completed", action, flush=True)


if __name__ == "__main__":
    main()
