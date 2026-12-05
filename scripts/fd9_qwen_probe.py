"""Measure generation and two-model compatibility on historical and synthetic inputs only."""

import asyncio
import json
import time

from fd9_qwen_common import HISTORY, LOCAL, WORK, dump, read, sha, utc
from fd9_qwen_model import serve
from fd9_qwen_retrieval import service, ToolHost, watch_sample, references


async def placement(label, cfg, coexist):
    from fd6_search import client, retrieve

    result = {
        "label": label,
        "config": cfg,
        "coexist": coexist,
        "start": utc(),
        "samples": [],
    }

    async def monitor():
        while True:
            result["samples"].append(await asyncio.to_thread(watch_sample))
            await asyncio.sleep(1)

    async def actions(backend):
        brief = [
            {
                "role": "user",
                "content": "What is two plus two? Reply with the numeral only.",
            }
        ]
        doc = read(HISTORY / "receipts/S10-r1-u44.json")["text"]
        messages = [
            {
                "role": "system",
                "content": "This is a fixed preflight on an archived text. Reply with the single English word 'received'.",
            },
            {"role": "user", "content": doc},
        ]

        async def call(i, msg):
            t = time.monotonic()
            out = await asyncio.to_thread(
                backend.generate,
                "format",
                f"qwen-probe-{label}-{i}",
                msg,
                phase="preflight",
                probe_max=512,
            )
            ch = out["choices"][0]
            result.setdefault("calls", []).append(
                {
                    "id": i,
                    "seconds": time.monotonic() - t,
                    "usage": out["usage"],
                    "timings": out.get("timings", {}),
                    "native_finish": ch["finish_reason"],
                    "has_ordinary": bool(ch["message"].get("content")),
                }
            )

        if coexist:
            async with client() as conn:
                id, q, expected = references()[0]
                t = time.monotonic()
                rec = await retrieve(conn, q)
                result["retrieval_s"] = time.monotonic() - t
                result["exact_search_wire"] = rec["text"] == expected
                await call(1, brief)
                await call(2, messages)
        else:
            await call(1, brief)
            await call(2, messages)

    start = time.monotonic()
    mon = asyncio.create_task(monitor())
    try:
        if coexist:
            async with service(storage=cfg.get("retrieval_mode") == "host_weights"):
                with serve(cfg, "profile-" + label) as (b, i):
                    result["model_load_s"] = i["load_s"]
                    await actions(b)
                    if (
                        label == "host-weight-shared"
                        and not (WORK / "system/expansion-headroom.json").exists()
                    ):
                        from fd9_qwen_capacity import measure

                        measure()
        else:
            with serve(cfg, "profile-" + label) as (b, i):
                result["model_load_s"] = i["load_s"]
                await actions(b)
    except Exception as exc:
        result["fault"] = type(exc).__name__ + ": " + str(exc)[:240]
    finally:
        mon.cancel()
        try:
            await mon
        except asyncio.CancelledError:
            pass
    result["wall_s"] = time.monotonic() - start
    for k, fn in (
        ("ram_available", min),
        ("swap_used", max),
        ("vram_mib", max),
        ("gpu_percent", max),
    ):
        result[k] = fn((s[k] for s in result["samples"]), default=None)
    result["samples_count"] = len(result.pop("samples"))
    dump(
        WORK / "system" / ("placement-" + label + "-" + str(time.time_ns()) + ".json"),
        result,
    )
    print(
        label,
        [
            (
                x["id"],
                x["usage"].get("prompt_tokens"),
                x["timings"].get("predicted_per_second"),
            )
            for x in result.get("calls", [])
        ],
        result.get("exact_search_wire"),
        result.get("fault"),
        flush=True,
    )
    return result


async def measured_profiles():
    from fd9_qwen_model import default_config

    setups = [
        ("gpu-alone", default_config(30, 32768, "q8_0"), False),
        ("shared-a", default_config(0, 32768, "f16"), True),
        ("shared-b", default_config(8, 32768, "q8_0"), True),
        (
            "host-weight-shared",
            default_config(25, 32768, "q8_0") | {"retrieval_mode": "host_weights"},
            True,
        ),
    ]
    for name, cfg, together in setups:
        if any(
            not read(p).get("fault")
            for p in (WORK / "system").glob("placement-" + name + "-*.json")
        ):
            continue
        await placement(name, cfg, together)


async def tools_and_roles(backend, label):
    from fd6_search import client
    from fd9_qwen_actor import ordinary
    from fd9_qwen_schemas import BLOCK, CURATE, EVID, REFLECT, obj, S

    hist = LOCAL / "parallel_runs/fd8/receipts"
    fixture = read(hist / "core-U03-H-u02.json")
    doc = read(hist / "core-U03-H-u09.json")["request"]["args"]["docid"]
    q = fixture["request"]["args"]["query"]
    result = {"fixture": "previous FD8 U03 H tool receipts 2,9,10", "steps": []}
    async with client() as conn:
        tool = ToolHost("qwen-fixture-" + label, "fixture", "shared", "preflight", conn)
        msgs = [
            {
                "role": "user",
                "content": "This is a local engineering exercise. First use search for this exact query: "
                + q
                + ". The second result contains a long document. Then use read_document for page 0 and page 1 of that same document. Return a short ordinary answer describing what was present on each page. Please use the actual tools.",
            }
        ]
        done = set()
        ids = set()
        for turn in range(1, 7):
            tool.turn = turn
            rsp = await asyncio.to_thread(
                backend.generate,
                "actor",
                f"qwen-fixture-{label}-d{turn}",
                msgs,
                tool.schemas,
                phase="preflight",
                probe_max=2048,
            )
            m, finish = ordinary(rsp["choices"][0], ids)
            calls = m.get("tool_calls") or []
            info = {
                "turn": turn,
                "native_calls": len(calls),
                "raw_finish": rsp["choices"][0]["finish_reason"],
                "normalized_finish": finish,
                "ordinary": bool(m["content"]),
                "reply_ids": [],
            }
            result["steps"].append(info)
            msgs.append(m)
            if not calls:
                break
            seen = frozenset(tool.seen)
            for c in calls:
                name = c["function"]["name"]
                key = c["id"]
                ids.add(key)
                a = json.loads(c["function"]["arguments"])
                raw = await tool.operate(name, a, key, seen)
                msgs.append(
                    {"role": "tool", "tool_call_id": key, "content": raw["text"]}
                )
                info["reply_ids"].append(
                    {
                        "id_sha256": sha(key.encode()),
                        "name": name,
                        "ok": raw["ok"],
                        "sha256": sha(raw["text"].encode()),
                    }
                )
                if name == "search" and raw["ok"] and doc in tool.seen:
                    done.add("search")
                if (
                    name == "read_document"
                    and raw["ok"]
                    and a["docid"] == doc
                    and a.get("page", 0) in (0, 1)
                ):
                    done.add("page" + str(a.get("page", 0)))
        result.update(
            executed=sorted(done),
            normal_terminal=bool(m.get("content")) and finish == "stop" and not calls,
            matched_all_ids=len(ids)
            == sum(len(x["reply_ids"]) for x in result["steps"]),
        )
        blocked = await tool.operate(
            "read_document",
            {"docid": "unseen-engineering-only", "page": 0},
            "fixture-unseen",
            frozenset(tool.seen),
        )
        result["unseen_denied"] = not blocked["ok"]
    # The payloads are synthetic. Answers to validation questions never enter preflight.
    prompts = {
        "reflect": "Return a no_insight reflection. There are no observed events or verified lessons in this synthetic fixture.",
        "curate": "A synthetic editor received no reflections. Return an empty edits array.",
        "support": "There are no observations in this synthetic fixture. Return unsupported, uncertain relations, and an empty witness list.",
        "block": "There are no observations. Return empty arrays.",
        "judge": "Return a JSON field result containing the English word correct.",
    }
    schemas = {
        "reflect": REFLECT,
        "curate": CURATE,
        "support": EVID,
        "block": BLOCK,
        "judge": obj({"result": S}),
    }
    from jsonschema import validate, ValidationError
    from fd9_qwen_model import LocalFault
    from fd9_qwen_common import ORIGINAL

    result["role_schema"] = {}
    for role, prompt in prompts.items():
        try:
            data = await asyncio.to_thread(
                backend.generate,
                role,
                "qwen-fixture-" + label + "-" + role,
                [{"role": "user", "content": prompt}],
                schema=schemas[role],
                phase="preflight",
                probe_max=1536,
            )
            if data["choices"][0]["finish_reason"] == "length":
                # The short engineering limit stopped the request. Exercise the
                # production format with the true physical capacity, under its own ID.
                if role == "support":
                    retry = [
                        {
                            "role": "system",
                            "content": (ORIGINAL / "prompts/support.txt").read_text(
                                encoding="utf8"
                            ),
                        },
                        {
                            "role": "user",
                            "content": json.dumps(
                                {
                                    "question": "What color is the reference cube?",
                                    "reference": "violet",
                                    "observations": [
                                        {
                                            "key": "w1",
                                            "text": "The reference cube is violet.",
                                        }
                                    ],
                                }
                            ),
                        },
                    ]
                else:
                    retry = [{"role": "user", "content": prompt}]
                result.setdefault("bounded_diagnostic_stops", []).append(role)
                data = await asyncio.to_thread(
                    backend.generate,
                    role,
                    "qwen-fixture-" + label + "-" + role + "-capacity",
                    retry,
                    schema=schemas[role],
                    phase="preflight",
                )
            m, f = ordinary(data["choices"][0])
            v = json.loads(m["content"])
            validate(v, schemas[role])
            result["role_schema"][role] = f == "stop"
        except (ValueError, RuntimeError, LocalFault, ValidationError) as exc:
            result["role_schema"][role] = type(exc).__name__
    result["passed"] = (
        result["executed"] == ["page0", "page1", "search"]
        and result["matched_all_ids"]
        and result["normal_terminal"]
        and result["unseen_denied"]
        and all(v is True for v in result["role_schema"].values())
    )
    dump(WORK / "system" / ("fixture-" + label + ".json"), result)
    print(
        "native tool fixture",
        result["executed"],
        "normal",
        result["normal_terminal"],
        "roles",
        result["role_schema"],
        flush=True,
    )
    return result
