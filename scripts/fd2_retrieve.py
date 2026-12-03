"""Calibrate canonical top-five retrieval, then dispatch the four original FD1 queries."""

import argparse
import asyncio
import json
import math
import sys
import time

from common import ROOT, canonical, dump, read, sha
from fd2_control import FD, PROTO, clock, epoch, remaining, reserve, settle, stamp

URL = "http://127.0.0.1:18080/mcp"


def client():
    import os

    from fastmcp import Client
    from fastmcp.client.transports import SSETransport

    os.environ["NO_PROXY"] = "127.0.0.1,localhost"
    return Client(SSETransport(URL))


def visible_docs(text):
    """Decode the official single array or adjoining text blocks without altering actor input."""
    decoder = json.JSONDecoder()
    docs = []
    tail = text.strip()
    while tail:
        item, end = decoder.raw_decode(tail)
        docs.extend(item if isinstance(item, list) else [item])
        tail = tail[end:].lstrip()
    return docs


def docs_from(blocks):
    # FastMCP may represent a list as 5 individual JSON text blocks or one array.
    docs = []
    for b in blocks:
        if b["type"] != "text":
            raise ValueError("Unexpected MCP content")
        item = json.loads(b["text"])
        docs.extend(item if isinstance(item, list) else [item])
    if (
        len(docs) != 5
        or len({str(d["docid"]) for d in docs}) != 5
        or not all(
            isinstance(d["snippet"], str) and math.isfinite(d["score"]) for d in docs
        )
    ):
        raise ValueError("Invalid top-five results")
    return docs


async def fetch(c, id, query, purpose, setup=False, **meta):
    if not isinstance(query, str) or not query.strip():
        raise ValueError("Empty search")
    start = time.monotonic()
    reserve(
        id,
        "search",
        {"purpose": purpose, "query_sha256": sha(query.encode()), **meta},
        setup=setup,
    )
    try:
        timeout = min(180, remaining(setup))
        if timeout <= 0:
            raise TimeoutError("Over deadline")
        blocks = await asyncio.wait_for(
            c.call_tool("search", {"query": query}, timeout=timeout), timeout
        )
        wire = [b.model_dump(mode="json", exclude_none=True) for b in blocks]
        docs = docs_from(wire)
        pp = postprocess(wire)
        if visible_docs(pp.tool_str) != docs:
            raise ValueError(
                "Rank, score or visible window changed during postprocessing"
            )
        result = {
            "query": query,
            "wire": wire,
            "docs": docs,
            "tool_str": pp.tool_str,
            "id": id,
            "utc": stamp(),
        }
        dump(FD / "retrievals" / (id + ".json"), result)
        settle(
            id,
            status="ok",
            latency_seconds=round(time.monotonic() - start, 3),
            n=5,
            visible_sha256=sha(pp.tool_str.encode()),
            windows=[sha(d["snippet"].encode()) for d in docs],
            known_cost_usd=0,
        )
        return result
    except BaseException as exc:
        settle(
            id,
            status="error",
            error_type=type(exc).__name__,
            latency_seconds=round(time.monotonic() - start, 3),
            known_cost_usd=0,
        )
        raise


def postprocess(wire):
    vendor_src = str(ROOT / "vendor/finder/src")
    if vendor_src not in sys.path:
        sys.path.insert(0, vendor_src)
    from search_ttl.agent.tool_builders import MCPToolBuilder

    return MCPToolBuilder(mcp_url=URL, transport="sse").postprocess(wire)


async def calibration(c):
    if (FD / "system/ready.json").exists():
        return
    p = read(PROTO / "local_plan.json")
    results = []
    for i, s in enumerate(p["calibration"], 1):
        run = read(FD.parent / "fd1/timelines" / (s["run"] + ".json"))
        old = run["calls"][s["step"] - 1]
        id = f"cal-{i}"
        path = FD / "retrievals" / (id + ".json")
        new = (
            read(path)
            if path.exists()
            else await fetch(
                c, id, old["arguments"]["query"], "calibration", setup=True
            )
        )
        a = [str(d["docid"]) for d in old["docs"]]
        b = [str(d["docid"]) for d in new["docs"]]
        h0 = {str(d["docid"]): d["window_sha256"] for d in old["docs"]}
        results.append(
            {
                "call": id,
                "historical_run": s["run"],
                "search_no": s["step"],
                "same_rank_count": sum(x == y for x, y in zip(a, b)),
                "same_ids_out_of_five": len(set(a) & set(b)),
                "same_visible_windows": sum(
                    h0.get(str(d["docid"])) == sha(d["snippet"].encode())
                    for d in new["docs"]
                ),
                "response_hash": sha(canonical(new["docs"])),
            }
        )
    dump(FD / "system/calibration_comparison.json", results)
    if results[0]["response_hash"] != results[2]["response_hash"]:
        raise ValueError("Repeated real query changed")
    exact = all(
        r["same_rank_count"] == 5 and r["same_visible_windows"] == 5 for r in results
    )
    if not exact:
        review_path = PROTO / "calibration_review.json"
        if not review_path.exists():
            raise RuntimeError(
                "Historical comparison differs; inspect saved ranks and loaded configuration"
            )
        audit = read(review_path)
        if (
            audit.get("observed_results_sha256") != sha(canonical(results))
            or not audit.get("equivalent_configuration")
            or not audit.get("reason")
        ):
            raise ValueError(
                "Configuration review does not identify these actual calibration calls"
            )
    if remaining(True) <= 0:
        raise TimeoutError("Calibration exceeded preparation cap")
    now = clock()
    until = (
        None
        if remaining(True) == float("inf")
        else min(now + 45 * 60, epoch(read(PROTO / "plan.json")["hard_cutoff_utc"]))
    )
    dump(
        FD / "system/ready.json",
        {
            "ready_utc": stamp(),
            "total_deadline_epoch": until,
            "calibration": results,
            "historical_reproduction": "exact_top5_and_windows"
            if exact
            else "approximate",
            "tools": ["search"],
            "config_sha256": sha(
                canonical(
                    [
                        read(PROTO / "sources.lock.json")["retrieval_resources"],
                        "eos",
                        True,
                        512,
                        5,
                        "float16",
                        "IndexFlatIP",
                        "official-default-prefix",
                    ]
                )
            ),
        },
    )


async def go(mode):
    if remaining(mode == "calibrate") <= 0:
        raise TimeoutError("Original scheduling window closed")
    async with client() as c:
        schemas = await c.list_tools()
        if [s.name for s in schemas] != ["search"]:
            raise RuntimeError("Unexpected tools")
        schema = schemas[0].inputSchema
        if (
            set(schema.get("properties", {})) != {"query"}
            or schema.get("required") != ["query"]
            or schema["properties"]["query"].get("type") != "string"
        ):
            raise RuntimeError("Unexpected search schema")
        dump(
            FD / "system/tool_schema.json",
            schemas[0].model_dump(mode="json", exclude_none=True),
        )
        if mode == "calibrate":
            await calibration(c)
            return
        if not (FD / "system/ready.json").exists():
            raise RuntimeError("Calibration required")
        for row in read(PROTO / "local_plan.json")["queries"]:
            id = row["id"]
            query = read(FD / "queries" / (id + ".json"))["query"]
            if sha(query.encode()) != row["query_sha256"]:
                raise ValueError("Frozen query changed")
            await fetch(
                c, "local-" + id, query, "local_replay", case="V01", state=row["state"]
            )
        print("Four real searches complete")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["calibrate", "replay"])
    asyncio.run(go(p.parse_args().mode))
