"""FD9 coordinator. Stage barriers are durable and all paid roles share one ledger."""

import argparse
import asyncio
import json
import time
from types import SimpleNamespace

from experiment_runtime.scheduler import coordinator, ordered
from fd9_common import (
    FD,
    LOCAL,
    P,
    digest,
    filehash,
    lock,
    manifest,
    read,
    require_seal,
    setup,
    time_lock,
    utc,
    verified_asset,
)
from parallel_experiment import STUDIES, activate_host


def provider():
    from fd7_control import account, call, payload, session
    from fd9_actor import menu

    if (FD / "system/format.json").exists():
        return
    with session() as sess:
        assert account(sess)
    q = [
        {
            "role": "user",
            "content": "Synthetic interface check. Use the search tool to find the founding year of a fictional museum. Make a tool call first.",
        }
    ]
    first = call("preflight-1", "format", payload(q, menu()), phase="preflight")
    m = first["choices"][0]["message"]
    calls = m["tool_calls"]
    assert calls and all(t["function"]["name"] == "search" for t in calls)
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
            "tool_call_id": t["id"],
            "content": "Synthetic fixture. The year is 1987.",
        }
        for t in calls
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
            "roundtrip": True,
            "request_ids": ["preflight-1", "preflight-2"],
        },
    )


async def engineering():
    from fd4_tools import page_of, reader
    from fd7_runner import Run
    from fd9_actor import menu

    if (FD / "system/engineering.json").exists():
        return
    corpus, tok = reader()
    hist = LOCAL / "parallel_runs/fd8/receipts"
    old = [
        read(hist / (stem + ".json")) for stem in ("core-U03-H-u09", "core-U03-H-u10")
    ]
    doc = old[0]["request"]["args"]["docid"]
    run = SimpleNamespace(
        id="engineering",
        arm="H",
        base={"schemas": []},
        schemas=menu(),
        turn=1,
        used=0,
        meta={"phase": "preflight"},
        ops=[],
        seen={doc},
    )
    actual = [
        await Run.operate(
            run,
            "read_document",
            {"docid": doc, "page": i},
            "engineering-" + str(i),
            {doc},
        )
        for i in (0, 1)
    ]
    assert all(
        r["ok"] and r["text"] == o["text"] and r["ranges"] == o["ranges"]
        for r, o in zip(actual, old)
    )
    source = corpus.get(doc)
    assert actual[0]["ranges"][0]["chars"][1] == actual[1]["ranges"][0]["chars"][0]
    assert all(
        source[s["chars"][0] : s["chars"][1]] == json.loads(r["text"])["text"]
        for r in actual
        for s in r["ranges"]
    )
    denied = await Run.operate(
        run, "read_document", {"docid": doc}, "engineering-deny", set()
    )
    invalid = await Run.operate(
        run,
        "read_document",
        {"docid": doc, "page": 1000000},
        "engineering-range",
        {doc},
    )
    assert (
        not denied["ok"]
        and "not visible" in denied["text"]
        and not invalid["ok"]
        and "page_out_of_range" in invalid["text"]
    )
    sample = "甲𐐷éΩ💡" * 67
    pages = []
    more = True
    while more:
        part, more, span, _, n = page_of(sample, tok, len(pages), size=64)
        assert sample[slice(*span)] == part and n <= 64
        pages.append(part)
    assert "".join(pages) == sample
    assert [x["function"]["name"] for x in menu()] == ["search", "read_document"]
    assert digest(menu()) == read(P / "config.redacted.json")["schema_sha256"]
    lock(
        FD / "system/engineering.json",
        {
            "page0_page1_exact": True,
            "reference": ["core-U03-H-u09", "core-U03-H-u10"],
            "page_receipts": [digest(r) for r in actual],
            "unicode_single_line_pages": len(pages),
            "unseen_denied": True,
            "out_of_range_denied": True,
            "schema_sha256": digest(menu()),
            "tokenizer_prewarmed": True,
            "old_release_checks": read(FD / "system/old-verifications.json"),
        },
    )


def cases_for(phase):
    return [m for m in manifest()["cases"] if m["cohort"] == phase]


def seal(phase):
    out = {
        m["case"] + "-" + slot: filehash(
            FD / "runs" / (m["case"] + "-" + slot + ".json")
        )
        for m in cases_for(phase)
        for slot in m["order"]
    }
    return time_lock(FD / "system" / (phase + "-seal.json"), {"runs": out})


async def collection(phase, rt):
    from experiment_runtime.service import scalar_service
    from fd4_tools import reader
    from fd7_search import calibrate
    from fd9_actor import actor
    from fd9_sample import release_inputs

    if phase == "validation":
        verified_asset()
        release_inputs(phase, answers=False)
    if phase == "source-reserve" and not read(P / "source_reserve_gate.json")["open"]:
        raise ValueError("Reserve closed")
    if (FD / "system" / (phase + "-seal.json")).exists():
        return seal(phase)
    reader()
    async with scalar_service():
        await calibrate()
        assert (
            read(FD / "receipts/calibration.json")["text"]
            == read(LOCAL / "fd4/retrievals/cal-1.json")["tool_str"]
        )
        cases = cases_for(phase)
        if phase == "validation":

            async def one(m):
                for a in m["order"]:
                    await actor(m["case"], a, phase)

            await ordered(cases, one, rt.independent)
        else:

            async def attempt(job):
                c, rep = job
                return await actor(c, "K", phase, rep)

            await ordered(
                [(m["case"], rep) for rep in ("r1", "r2", "r3") for m in cases],
                attempt,
                rt.independent,
            )
    return seal(phase)


async def grades(phase, rt):
    from fd4_tools import reader
    from fd9_sample import release_inputs
    from fd9_score import grade

    reader()
    proof = require_seal(phase)["runs"]
    release_inputs(phase, answers=True)

    async def one(rid):
        path = FD / "runs" / (rid + ".json")
        assert filehash(path) == proof[rid]
        async with rt.graders:
            return await asyncio.to_thread(grade, read(path))

    vals = await ordered(proof, one, 2)
    return lock(
        FD / "system" / (phase + "-grades.json"), {v["run"]: digest(v) for v in vals}
    )


async def phase(action, rt):
    from fd7_paths import initialize
    from fd9_learn import curate, freeze_assets, grades_by_case, review, seal_sources
    from fd9_protocol import check
    from fd9_score import reserve

    initialize()
    check()
    import fd7_control
    from experiment_runtime.payment import reconcile

    if reconcile(fd7_control)["unresolved"]:
        raise RuntimeError("Unsettled paid requests require provider accounting")
    t0 = time.monotonic()
    started = utc()
    try:
        if action == "preflight":
            from experiment_runtime.service import scalar_service
            from fd7_search import calibrate

            await engineering()
            async with scalar_service():
                await calibrate()
                assert (
                    read(FD / "receipts/calibration.json")["text"]
                    == read(LOCAL / "fd4/retrievals/cal-1.json")["tool_str"]
                )
            provider()
        elif action == "collect-core":
            await collection("source-core", rt)
        elif action == "grade-source-core":
            await grades("source-core", rt)
        elif action == "source-reserve":
            read(FD / "system/source-core-grades.json")
            rows = grades_by_case("source-core")
            gate = time_lock(
                P / "source_reserve_gate.json",
                {
                    "open": reserve(rows),
                    "distinct_wrong": sum(r["wrong"] > 0 for r in rows),
                    "distinct_mixed_supported": sum(
                        r["wrong"] > 0 and r["supported_correct"] > 0 for r in rows
                    ),
                    "completely_scored_slots": sum(
                        r["correct"] + r["wrong"] + r["unknown"] for r in rows
                    ),
                    "core_seal_sha256": filehash(FD / "system/source-core-seal.json"),
                    "core_grades_sha256": filehash(
                        FD / "system/source-core-grades.json"
                    ),
                },
            )
            if gate["open"]:
                await collection("source-reserve", rt)
                await grades("source-reserve", rt)
        elif action == "seal-sources":
            seal_sources()
        elif action in ("analyze-sources", "reflect"):
            await review("compare" if action == "analyze-sources" else "reflect", rt)
        elif action == "curate":
            curate()
        elif action == "freeze-assets":
            freeze_assets()
        elif action == "evaluate":
            await collection("validation", rt)
        elif action == "grade-new":
            await grades("validation", rt)
    finally:
        lock(
            FD / "system" / f"runtime-{time.time_ns()}.json",
            {
                "action": action,
                "start": started,
                "end": utc(),
                "wall_seconds": time.monotonic() - t0,
                "peak": dict(rt.peak),
                "events": rt.events,
                "clock": "process monotonic seconds",
            },
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=[
            "freeze-plan",
            "preflight",
            "collect-core",
            "grade-source-core",
            "source-reserve",
            "seal-sources",
            "analyze-sources",
            "reflect",
            "curate",
            "freeze-assets",
            "evaluate",
            "grade-new",
            "analyze-new",
            "report",
            "verify",
            "seal",
        ],
    )
    a = parser.parse_args().action
    if a == "verify":
        from fd9_release import verify

        return verify()
    setup()
    if a == "freeze-plan":
        from fd9_protocol import freeze

        return freeze()
    if a in ("analyze-new", "report", "seal"):
        from fd9_report import finish

        return finish(a)
    with coordinator(STUDIES, "fd9") as rt:
        activate_host(rt.directory)
        asyncio.run(phase(a, rt))


if __name__ == "__main__":
    main()
