"""Single-attempt official DeepSeek transport with durable reservations and private wire receipts."""

import json
import os
import re
import time
from datetime import UTC, datetime
from decimal import Decimal

import requests
from common import ROOT, read, sha
from fd5_control import FD, PROTO, conservative, reserve, rows, settle, stamp
from fd5_paths import left

D = Decimal
ENDPOINT = "https://api.deepseek.com/chat/completions"
PRIVATE = FD / "http"


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as out:
        json.dump(value, out, ensure_ascii=False, separators=(",", ":"))
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, path)


def payload(messages, tool=None, max_tokens=None):
    plan = read(PROTO / "plan.json")
    p = {
        k: plan[k]
        for k in ("model", "thinking", "reasoning_effort", "top_p", "max_tokens")
    }
    p["messages"] = messages
    if tool:
        p.update(tools=tool if isinstance(tool, list) else [tool], tool_choice="auto")
    if max_tokens is not None:
        p["max_tokens"] = max_tokens
    return p


def cost_from_usage(u, start, end):
    nums = [
        u.get(k)
        for k in (
            "prompt_cache_hit_tokens",
            "prompt_cache_miss_tokens",
            "completion_tokens",
        )
    ]
    if (
        not all(type(n) is int and n >= 0 for n in nums)
        or sum(nums[:2]) != u.get("prompt_tokens")
        or sum(nums) != u.get("total_tokens")
    ):
        return None, None

    def band(t):
        # This run is on 3 December 2026, a normal Thursday in China.
        return (
            "peak"
            if t.weekday() < 5 and (1 <= t.hour < 4 or 6 <= t.hour < 10)
            else "offpeak"
        )

    if band(start) != band(end):
        return None, None
    price = read(PROTO / "price_snapshot.json")[band(start)]
    return float(
        sum(D(n) * D(str(price[k])) for k, n in zip(("hit", "miss", "out"), nums))
        / 1000000
    ), band(start)


def send(id, purpose, body, **meta):
    account = "local" if meta.get("arm", "").startswith("L") else "main"
    raw, bound, worst = conservative(body)
    fingerprint = sha(raw)
    output = PRIVATE / (id + ".response.json")
    existing = next((r for r in rows("http") if r["id"] == id), None)
    if existing:
        if (
            existing["status"] == "ok"
            and existing.get("request_sha256") == fingerprint
            and output.exists()
            and sha(output.read_bytes()) == existing["private_response_sha256"]
        ):
            return read(
                output
            )  # Same run and logical step after interruption; no new draw.
        raise RuntimeError(
            "Prior attempt is unresolved, failed, or has a different request"
        )
    key = (ROOT / "api.txt").read_text(encoding="utf-8-sig").strip()
    if not re.fullmatch(r"sk-[A-Za-z0-9_-]+", key):
        raise ValueError("Invalid private credential file")
    floor = (
        read(PROTO / "plan.json")["final_and_grading_floor_usd"][account]
        if purpose in ("actor", "format")
        else (0.005 if purpose == "terminal" else 0)
    )
    if purpose == "actor":
        floor = max(
            D(str(floor)), worst + D("0.006") + D("0.004") * len(body.get("tools", []))
        )
    if left(account) < (12 if purpose == "actor" else 3):
        raise TimeoutError("Insufficient time before stage cutoff")
    reserve(
        id,
        "http",
        {
            "purpose": purpose,
            "method": "POST",
            "host": "api.deepseek.com",
            "path": "/chat/completions",
            "request_sha256": fingerprint,
            "input_upper_tokens": bound,
            "output_upper_tokens": body["max_tokens"],
            "billable_generation": True,
            "requested_model": body["model"],
            **meta,
        },
        worst,
        floor,
    )
    PRIVATE.mkdir(parents=True, exist_ok=True)
    request = PRIVATE / (id + ".request.json")
    request.write_bytes(raw)
    start = datetime.now(UTC)
    tick = time.monotonic()
    rec = {"status": "unsettled", "known_cost_usd": None}
    try:
        with requests.Session() as sess:
            response = sess.post(
                ENDPOINT,
                data=raw,
                headers={
                    "Authorization": "Bearer " + key,
                    "Content-Type": "application/json",
                },
                allow_redirects=False,
                timeout=(
                    min(8, max(1, left(account) / 3)),
                    min(175, max(1, left(account) - 1)),
                ),
            )
        rec.update(
            http_status=response.status_code,
            provider_request_id=response.headers.get("x-request-id")
            or response.headers.get("x-ds-trace-id"),
        )
        data = response.json()
        save(output, data)
        rec["private_response_sha256"] = sha(output.read_bytes())
        if response.status_code != 200:
            rec.update(
                status="http_error",
                error_type=str((data.get("error") or {}).get("type", "HTTP"))[:60],
            )
            raise RuntimeError("Provider returned HTTP error")
        u = data.get("usage") or {}
        cost, band = cost_from_usage(u, start, datetime.now(UTC))
        c = data["choices"][0]
        rec.update(
            status="ok",
            known_cost_usd=cost,
            billing_band=band,
            returned_model=data.get("model"),
            provider_fingerprint=data.get("system_fingerprint"),
            finish_reason=c.get("finish_reason"),
            usage={
                k: u.get(k)
                for k in (
                    "prompt_tokens",
                    "prompt_cache_hit_tokens",
                    "prompt_cache_miss_tokens",
                    "completion_tokens",
                    "total_tokens",
                )
            },
            reasoning_tokens_included=(u.get("completion_tokens_details") or {}).get(
                "reasoning_tokens"
            ),
            tool_call_count=len(c["message"].get("tool_calls") or []),
        )
        if data.get("model") != body["model"]:
            save(FD / "system/identity_stop.json", {"id": id, "utc": stamp()})
            rec["status"] = "identity_changed"
            raise RuntimeError("Model identity changed")
        pin = FD / "system/provider.json"
        identity = {
            "model": data.get("model"),
            "fingerprint": data.get("system_fingerprint"),
        }
        if pin.exists() and read(pin) != identity:
            save(FD / "system/identity_stop.json", {"id": id, "utc": stamp()})
            rec["status"] = "identity_changed"
            raise RuntimeError(
                "Provider fingerprint changed; stop for comparability review"
            )
        if purpose == "format":
            save(pin, identity)
        if cost is not None and D(str(cost)) > worst:
            rec["status"] = "invalid_bound"
            raise RuntimeError("Usage exceeded reserved bound")
        return data
    except Exception as err:  # noqa: BLE001 - preserve an unresolved reservation for every transport failure
        if rec["status"] == "unsettled":
            rec["error_type"] = type(err).__name__
        raise RuntimeError(
            "FD5 request failed: " + id + " (" + rec["status"] + ")"
        ) from None
    finally:
        settle(id, **rec, seconds=round(time.monotonic() - tick, 3))
        print(
            id, rec["status"], rec.get("http_status"), rec["known_cost_usd"], flush=True
        )


def search_schema():
    schema = read(FD / "system/tool_schema.json")
    return {
        "type": "function",
        "function": {
            "name": schema["name"],
            "description": schema["description"],
            "parameters": schema["inputSchema"],
        },
    }


def format_probe():
    msg = [
        {
            "role": "user",
            "content": "Call the search tool for the opening date of the fictional Example Archive. Make one tool call.",
        }
    ]
    data = send("provider-format", "format", payload(msg, search_schema(), 16384))
    calls = data["choices"][0]["message"].get("tool_calls") or []
    if not any(
        c["function"]["name"] == "search"
        and isinstance(json.loads(c["function"]["arguments"]).get("query"), str)
        for c in calls
    ):
        raise RuntimeError("No usable provider tool call")
    assistant = {
        k: v
        for k, v in data["choices"][0]["message"].items()
        if k in ("role", "content", "reasoning_content", "tool_calls")
    }
    follow = [
        *msg,
        assistant,
        *[
            {
                "role": "tool",
                "tool_call_id": c["id"],
                "content": "Synthetic test fixture. The fictional archive opened in 1987.",
            }
            for c in calls
        ],
        {"role": "user", "content": "Give the year from this synthetic fixture."},
    ]
    echo = send("provider-format-return", "format", payload(follow, max_tokens=16384))
    if "1987" not in (echo["choices"][0]["message"].get("content") or ""):
        raise RuntimeError("Provider did not complete paired tool turn")
    save(
        FD / "system/format_ok.json",
        {"utc": stamp(), "normal_tool_call": True, "synthetic_queries_dispatched": 0},
    )


if __name__ == "__main__":
    format_probe()
