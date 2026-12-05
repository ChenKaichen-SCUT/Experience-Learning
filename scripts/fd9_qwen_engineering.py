"""Isolated engineering fixtures for real capacity, ordinary history and one/two-task scheduling."""

import asyncio
import time

from fd9_qwen_common import HISTORY, WORK, digest, dump, read
from fd9_qwen_context import project
from fd9_qwen_model import serve
from fd9_qwen_retrieval import references, service


def context_check(b):
    old = sorted((HISTORY / "http").glob("S10-r1-d*.request.json"))[-1]
    req = read(old)
    msgs = [
        {k: v for k, v in m.items() if k not in ("reasoning", "reasoning_content")}
        for m in req["messages"]
    ]
    vis, log = project(b, msgs, req["tools"], b.config["minimum_output_space"])
    last = max(
        i
        for i, m in enumerate(msgs)
        if m["role"] == "assistant" and m.get("tool_calls")
    )
    assert vis[:2] == msgs[:2] and vis[last:] == msgs[last:]
    assert [m["tool_call_id"] for m in msgs if m["role"] == "tool"] == [
        m["tool_call_id"] for m in vis if m["role"] == "tool"
    ]
    assert log["actual_tokens"] == b.count(vis, req["tools"])
    return {
        "source_request": old.name.split(".")[0],
        "policy_check": log,
        "all_reply_ids_preserved": True,
        "newest_batch_identical": True,
        "fixed_material_identical": True,
    }


def long_window(b, label, target):
    # Content-independent engineering padding; the last visible string tests the end of the long prompt.
    unit = "One preserved local context line describes a room with a window. "
    tag = "LANTERN"

    def msg(n):
        return [
            {
                "role": "system",
                "content": "Reply with only the capitalized word specified at the end of the message.",
            },
            {
                "role": "user",
                "content": unit * n
                + "End of context. The specified word is "
                + tag
                + ".",
            },
        ]

    lo, hi = 1, target
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if b.count(msg(mid)) > target:
            hi = mid
        else:
            lo = mid
    messages = msg(lo)
    r = b.generate("format", "qwen-window-" + label, messages, phase="preflight")
    ch = r["choices"][0]
    return {
        "requested_prompt_tokens": target,
        "actual_prompt_tokens": r["usage"]["prompt_tokens"],
        "generated_tokens": r["usage"]["completion_tokens"],
        "visible_end_marker": tag in (ch["message"].get("content") or ""),
        "finish_reason": ch["finish_reason"],
        "timings": r.get("timings", {}),
    }


async def schedule(b, mode, label):
    from fd6_search import client, retrieve

    gate = asyncio.Lock()
    results = {}

    async def one(job):
        alias, q, expected = references()[job]
        async with client() as conn:
            async with gate:
                rec = await retrieve(conn, q)
            assert rec["text"] == expected
            msgs = [
                {
                    "role": "system",
                    "content": "You are testing receipt delivery. Reply with the single English word received.",
                },
                {
                    "role": "user",
                    "content": rec["docs"][0]["snippet"] if job == 0 else rec["text"],
                },
            ]
            for turn in (1, 2):
                async with gate:
                    ident = f"qwen-schedule-{label}-{mode}-{job}-{turn}"
                    data = await asyncio.to_thread(
                        b.generate,
                        "format",
                        ident,
                        msgs,
                        phase="preflight",
                        probe_max=256,
                        probe_seed=19206 + job * 2 + turn,
                    )
                ch = data["choices"][0]
                m = ch["message"]
                results[str((job, turn))] = {
                    "hash": digest(m.get("content") or ""),
                    "finish": ch["finish_reason"],
                    "usage": data["usage"],
                    "timings": data.get("timings", {}),
                }
                # The second timing probe is independently prescribed. It can
                # still run after a diagnostic length stop without inventing an answer.
                msgs = [
                    msgs[0],
                    {
                        "role": "user",
                        "content": msgs[1]["content"] + "\nConfirm delivery.",
                    },
                ]

    start = time.monotonic()
    if mode == 1:
        for j in (0, 1):
            await one(j)
    else:
        await asyncio.gather(*(one(j) for j in (0, 1)))
    return {"width": mode, "seconds": time.monotonic() - start, "calls": results}


async def suite(cfg, label, include_window=True):
    from fd9_qwen_probe import tools_and_roles
    from fd9_qwen_retrieval import pages

    storage = cfg.get("retrieval_mode") == "host_weights"
    async with service(storage=storage):
        with serve(cfg, "suite-" + label) as (b, info):
            if storage:
                from fd9_qwen_retrieval import boundary_checks

                db = WORK / "system" / ("retrieval-boundaries-" + label + ".json")
                if not db.exists():
                    dump(db, await boundary_checks())
                if not all(row["exact"] for row in read(db)):
                    raise RuntimeError("Storage placement changes a boundary retrieval")
            dp = WORK / "system" / ("context-probe-" + label + ".json")
            if not dp.exists():
                dump(dp, context_check(b))
            f = WORK / "system" / ("fixture-" + label + ".json")
            result = read(f) if f.exists() else await tools_and_roles(b, label)
            if not result["passed"]:
                raise RuntimeError(
                    "Local tool/role fixture incomplete; check actual receipts"
                )
            if include_window:
                wp = WORK / "system" / ("window-" + label + ".json")
                if not wp.exists():
                    dump(
                        wp,
                        await asyncio.to_thread(
                            long_window, b, label, min(cfg["context"] - 2560, 35000)
                        ),
                    )
            dp = WORK / "system/pages.json"
            if not dp.exists():
                dump(dp, pages())
        for width in (1, 2):
            out = WORK / "system" / f"schedule-{label}-{width}.json"
            if out.exists():
                continue
            with serve(cfg, f"schedule-{label}-{width}") as (b, info):
                dump(out, await schedule(b, width, label))


async def control_loop_check(cfg, label):
    """Run a synthetic problem through the pinned upstream entry and replay the same receipts."""
    from fd6_search import client
    from fd9_qwen_actor import actor
    from fd9_qwen_common import filehash
    from fd9_qwen_model import records
    from fd9_qwen_retrieval import ToolHost

    rid = "qwen-wiring-" + label
    case = "engineering"
    question = "The following is a local arithmetic fixture. There are two wooden cubes and three more wooden cubes. How many wooden cubes are specified in this question?"
    async with service(storage=cfg.get("retrieval_mode") == "host_weights"):
        with serve(cfg, "wiring-" + label) as (b, _):
            async with client() as conn:
                first = await actor(
                    b, case, "N", question, conn, asyncio.Lock(), "preflight", rid
                )
                before = len(records())
                second = await actor(
                    b, case, "N", question, conn, asyncio.Lock(), "preflight", rid
                )
                assert first == second and len(records()) == before
                assert first["status"] == "completed" and first["final"].strip()
                fixture = "qwen-fixture-" + label
                host = ToolHost(fixture, "fixture", "shared", "preflight", conn)
                valid = 0
                for j in range(1, 5):
                    f = WORK / "receipts" / (fixture + f"-u{j:02d}.json")
                    old = read(f)
                    op = old["request"]
                    h = filehash(f)
                    host.turn = j if j < 4 else 4
                    got = await host.operate(
                        op["name"], op["args"], op["call_id"], frozenset(host.seen)
                    )
                    assert old["text"] == got["text"] and filehash(f) == h
                    valid += 1
    return dump(
        WORK / "system" / ("actor-wiring-" + label + ".json"),
        {
            "run": rid,
            "ordinary_terminal": True,
            "status": first["status"],
            "decisions": len(first["decisions"]),
            "matched_reopened_run": True,
            "extra_generation_calls_on_reopen": 0,
            "persisted_tools_replayed": valid,
            "matched_tool_bytes": True,
        },
    )
