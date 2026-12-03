"""Calibrate the canonical search configuration, then execute each arm’s actual queries."""

import asyncio
import json
import math
import sys
import time

from common import ROOT, canonical, dump, read, sha
from fd5_control import FD, remaining, reserve, settle, stamp

URL = "http://127.0.0.1:18081/mcp"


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
        timeout = min(
            180,
            remaining(
                setup, "local" if meta.get("arm", "").startswith("L") else "main"
            ),
        )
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


async def calibrate():
    from common import LOCAL

    OLD = LOCAL / "fd4"
    from fd5_paths import REPORT

    if (FD / "system/ready.json").exists():
        return
    out = []
    async with client() as c:
        schemas = await c.list_tools()
        schema = schemas[0].model_dump(mode="json", exclude_none=True)
        if len(schemas) != 1 or schema != read(OLD / "system/tool_schema.json"):
            raise ValueError("Tool schema differs")
        dump(FD / "system/tool_schema.json", schema)
        for i in range(1, 2):
            ident = f"cal-{i}"
            old = read(OLD / "retrievals" / (ident + ".json"))
            path = FD / "retrievals" / (ident + ".json")
            cur = (
                read(path)
                if path.exists()
                else await fetch(c, ident, old["query"], "calibration", setup=True)
            )
            same_ids = [str(d["docid"]) for d in cur["docs"]] == [
                str(d["docid"]) for d in old["docs"]
            ]
            same_text = all(
                x["snippet"] == y["snippet"] for x, y in zip(cur["docs"], old["docs"])
            )
            eps = max(
                abs(x["score"] - y["score"]) for x, y in zip(cur["docs"], old["docs"])
            )
            out.append(
                {
                    "id": ident,
                    "ranks_equal": same_ids,
                    "windows_equal": same_text,
                    "max_score_difference": eps,
                    "docs_sha256": sha(canonical(cur["docs"])),
                }
            )
        if not all(
            x["ranks_equal"]
            and x["windows_equal"]
            and x["max_score_difference"] <= 1e-5
            for x in out
        ):
            raise RuntimeError("FD5 calibration differs")
        if remaining(True) <= 0:
            raise TimeoutError("Setup deadline")
        data = {
            "ready_utc": stamp(),
            "calibration": out,
            "schema_sha256": sha(canonical(schema)),
            "reuse": "FD2 local assets; FD4 frozen comparator",
            "actual_service": read(FD / "system/loaded.json"),
            "large_files_downloaded": 0,
        }
        dump(FD / "system/ready.json", data)
        dump(REPORT / "retriever_preflight.json", data)


if __name__ == "__main__":
    asyncio.run(calibrate())
