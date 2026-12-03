"""Preflight a real two-turn wire and run original baseline from the four source states."""

import asyncio
import json

from fd5_http import search_schema
from fd6_control import call, payload
from fd6_paths import FD, LEARN, immutable, utc
from fd6_runner import run


def provider():
    path = FD / "system/format.json"
    if path.exists():
        return
    msg = [
        {
            "role": "user",
            "content": "Use search to look up the opening year of the fictional Sample Archive. Make one search call.",
        }
    ]
    first = call(
        "preflight-1", "format", payload(msg, [search_schema()]), phase="preflight"
    )
    a = {
        k: v
        for k, v in first["choices"][0]["message"].items()
        if k in ("role", "content", "tool_calls", "reasoning_content")
    }
    calls = a.get("tool_calls") or []
    assert calls and all(
        c["function"]["name"] == "search"
        and json.loads(c["function"]["arguments"])["query"]
        for c in calls
    )
    follow = [
        *msg,
        a,
        *[
            {
                "role": "tool",
                "tool_call_id": c["id"],
                "content": "Synthetic fixture only. The archive opened in 1987.",
            }
            for c in calls
        ],
        {"role": "user", "content": "Give the year in the synthetic return."},
    ]
    r = call("preflight-2", "format", payload(follow), phase="preflight")
    assert "1987" in r["choices"][0]["message"]["content"]
    immutable(
        path,
        {
            "model": r["model"],
            "fingerprint": r["system_fingerprint"],
            "usable_tool_calls": len(calls),
            "utc": utc(),
        },
    )


async def original():
    await asyncio.gather(*(run("learn-" + c + "-O", c, "O", "baseline") for c in LEARN))


if __name__ == "__main__":
    provider()
    asyncio.run(original())
