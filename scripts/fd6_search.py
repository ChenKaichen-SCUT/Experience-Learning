"""Search receipts use the loaded official MCP server and the same original byte-level rendering."""

import time

from common import LOCAL, read
from fd5_retrieve import client, docs_from, postprocess, visible_docs
from fd6_paths import FD, digest, immutable, live, utc


async def retrieve(c, query):
    res = await c.call_tool("search", {"query": query}, timeout=None)
    blocks = [b.model_dump(mode="json", exclude_none=True) for b in res]
    docs = docs_from(blocks)
    text = postprocess(blocks).tool_str
    assert visible_docs(text) == docs
    return {"text": text, "docs": docs, "blocks": blocks}


async def calibrate():
    if (FD / "system/ready.json").exists():
        return
    live()
    old = read(LOCAL / "fd4/retrievals/cal-1.json")
    async with client() as c:
        tools = await c.list_tools()
        schema = tools[0].model_dump(mode="json", exclude_none=True)
        assert len(tools) == 1 and schema == read(LOCAL / "fd5/system/tool_schema.json")
        start = time.monotonic()
        record = await retrieve(c, old["query"])
    assert [(x["docid"], x["snippet"]) for x in record["docs"]] == [
        (x["docid"], x["snippet"]) for x in old["docs"]
    ]
    diff = max(
        abs(x["score"] - y["score"]) for x, y in zip(record["docs"], old["docs"])
    )
    assert diff <= 1e-5
    immutable(FD / "receipts/calibration.json", record)
    immutable(
        FD / "system/ready.json",
        {
            "time": utc(),
            "seconds": round(time.monotonic() - start, 4),
            "schema_sha256": digest(schema),
            "rank_window_matches": 5,
            "max_score_difference": diff,
            "retriever": read(FD / "system/loaded.json"),
        },
    )
