"""Verify concurrent caller identity and exact scalar MCP output for two archived queries."""

import argparse
import asyncio
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from common import LOCAL, ROOT, canonical, read, sha
from experiment_runtime.scheduler import coordinator, ordered
from parallel_experiment import activate_host


async def check(rt):
    from experiment_runtime.search import client, retrieve
    from experiment_runtime.service import scalar_service
    from fd7_paths import initialize

    initialize()
    records = read(ROOT / "reports/runtime_audit/retriever_probe.json")["scalar"]
    aliases = [records[0]["receipt_alias"], records[-1]["receipt_alias"]]

    async def one(ident):
        old = read(LOCAL / "fd7/receipts" / (ident + ".json"))
        async with client() as c:
            new = await retrieve(c, old["request"]["args"]["query"])
        assert all(old[k] == new[k] for k in ("text", "docs", "blocks"))
        return {
            "id": ident,
            "full_wire_sha256": sha(old["text"].encode()),
            "fields_sha256": sha(canonical(new["docs"])),
        }

    async with scalar_service() as service:
        async with scalar_service() as attached:
            assert (
                not attached["owned"]
                and attached["process_pid"] == service["process_pid"]
            )
        started = time.monotonic()
        result = await ordered(aliases, one, 2)
        elapsed = time.monotonic() - started
    assert rt.peak["search"] == 1
    return {
        "unique_servers": 1,
        "second_attachment_reused_pid": True,
        "attached_to_existing": not service["owned"],
        "batch_size": 1,
        "concurrent_clients": 2,
        "peak_active_scalar_queries": rt.peak["search"],
        "service_intervals_s": [
            round(e - s, 4) for lane, _, _, s, e in rt.events if lane == "search"
        ],
        "two_queries_wall_s": round(elapsed, 4),
        "index_rows": service["index_rows"],
        "queries": result,
        "paid_requests": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    out = parser.parse_args().output
    with (
        TemporaryDirectory(dir=LOCAL, prefix="scalar-check-") as tmp,
        coordinator(Path(tmp), "engineering") as rt,
    ):
        activate_host(rt.directory)
        data = asyncio.run(check(rt))
    out.parent.mkdir(exist_ok=True, parents=True)
    out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf8", newline="\n")
