"""Run the frozen, deadline-limited DeepSeek decisions once; no search is dispatched."""

import argparse
import importlib.util
import json
import os
import re
import socket
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal

import requests
from common import ART, CODE, ROOT, canonical, read, sha
from fd1_review import load_trace, prefix
from fd1_sources import PLAN, PRIVATE
from requests.adapters import HTTPAdapter

API = "https://api.deepseek.com"
MODEL = "deepseek-flash"
WORK = PRIVATE / "probe"
LEDGER = WORK / "calls.json"
DESCRIPTION = (
    "Perform a search on a knowledge source. Returns top-5 hits with docid, score, and snippet. "
    "The snippet contains the document's contents (may be truncated based on token limits)."
)
SEARCH = {
    "type": "function",
    "function": {
        "name": "search",
        "description": DESCRIPTION,
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
}
D = Decimal


def now():
    return datetime.now(UTC)


def persist(path, value):
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


@contextmanager
def exclusive():
    WORK.mkdir(parents=True, exist_ok=True)
    lock = WORK / "running.lock"
    with lock.open("x", encoding="utf-8") as f:
        f.write(str(os.getpid()))
    try:
        yield
    finally:
        lock.unlink()


def prompts():
    file = CODE / "src/search_ttl/agent/prompts.py"
    spec = importlib.util.spec_from_file_location("finder_official_prompts", file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def form(plan, state=None, arm="vanilla"):
    mod = prompts()
    manual = (
        (ART / "experience/deepseek/finder.md").read_text(encoding="utf-8")
        if arm == "finder"
        else ""
    )
    if state:
        view = prefix(load_trace(state["run"]), state["after_search"])
        if sha(canonical(view)) != state["state_sha256"]:
            raise ValueError("Frozen prefix has changed")
        user = mod.render_user_prompt(view["question"], template="bcp")
        # This is a visible transcript, not a fabricated sequence of DeepSeek tool turns.
        user += "\n\nPrior searches and their returned text (chronological order):\n"
        user += json.dumps(view["history"], ensure_ascii=False, separators=(",", ":"))
    else:
        user = mod.render_user_prompt(
            "Use the search tool to look up the opening date of the fictional Example Archive.",
            template="bcp",
        )
    return {
        "model": MODEL,
        "thinking": plan["thinking"],
        "reasoning_effort": plan["reasoning_effort"],
        "max_tokens": plan["max_tokens"],
        "tools": [SEARCH],
        "tool_choice": "auto",
        "messages": [
            {"role": "system", "content": mod.render_system_prompt(manual)},
            {"role": "user", "content": user},
        ],
    }


def is_peak(t):
    return t.weekday() < 5 and (1 <= t.hour < 4 or 6 <= t.hour < 10)


def from_usage(plan, u, start, end):
    hit = u.get("prompt_cache_hit_tokens")
    miss = u.get("prompt_cache_miss_tokens")
    out = u.get("completion_tokens")
    if any(type(v) is not int or v < 0 for v in (hit, miss, out)) or hit + miss != u.get(
        "prompt_tokens"
    ):
        return None, None
    if is_peak(start) != is_peak(end):
        return None, None
    band = "peak" if is_peak(start) else "offpeak"
    rates = (D(str(v)) for v in plan["pricing_usd_per_million"][band])
    amount = sum(D(n) * p for n, p in zip((hit, miss, out), rates)) / D(1000000)
    return float(amount), band


def ledger_total(rows):
    return sum(
        (
            D(str(r["known_cost_usd"] if r["known_cost_usd"] is not None else r["reserved_usd"]))
            for r in rows
        ),
        D(0),
    )


def action(msg, finish):
    if finish == "length":
        return {"kind": "truncated", "actions": []}
    calls = msg.get("tool_calls") or []
    if calls:
        return {
            "kind": "tool_calls",
            "actions": [
                {
                    "name": c.get("function", {}).get("name"),
                    "arguments_raw": c.get("function", {}).get("arguments"),
                }
                for c in calls
            ],
        }
    if msg.get("content"):
        return {"kind": "final", "actions": [], "content": msg["content"]}
    return {"kind": "no_action", "actions": []}


def send(session, plan, ident, purpose, payload=None, state=None, arm=None):
    rows = read(LEDGER) if LEDGER.exists() else []
    if any(r["call_id"] == ident for r in rows):
        previous = next(r for r in rows if r["call_id"] == ident)
        return previous["status"] == "ok"  # Never resend an attempted request.
    gate = read(PLAN / "plan.json")
    deadline = datetime.fromisoformat(gate["no_new_model_after_utc"])
    start = now()
    if start >= deadline:
        raise RuntimeError("Model request cutoff has passed")
    limits = gate["probe"]["limits"]
    if len(rows) >= limits["max_total_http_attempts"] or (
        purpose == "actor" and sum(r["purpose"] == "actor" for r in rows) >= limits["max_actor"]
    ):
        raise RuntimeError("Request cap reached")
    body = (
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode() if payload else None
    )
    bound = (
        len(body) + 2048 if body else 0
    )  # UTF-8 byte upper bound plus internal formatting margin.
    cap = payload["max_tokens"] if payload else 0
    reservation = (D(bound) * D(".30") + D(cap) * D("1.20")) / D(1000000)
    if ledger_total(rows) + reservation > D(str(limits["new_usd"])):
        raise RuntimeError("Cost cap reached")
    r = {
        "call_id": ident,
        "purpose": purpose,
        "state": state["id"] if state else None,
        "state_sha256": state["state_sha256"] if state else None,
        "arm": arm,
        "model_requested": MODEL if payload else None,
        "endpoint": API + ("/chat/completions" if body else "/models"),
        "started_utc": start.isoformat(),
        "input_bound_tokens": bound,
        "max_output_tokens": cap,
        "reserved_usd": float(reservation),
        "known_cost_usd": None,
        "status": "reserved",
        "request_sha256": sha(body) if body else None,
        "visible_user_message_sha256": sha(payload["messages"][-1]["content"].encode())
        if payload
        else None,
        "system_sha256": sha(payload["messages"][0]["content"].encode()) if payload else None,
    }
    rows.append(r)
    persist(LEDGER, rows)
    if body:
        (WORK / (ident + ".request.json")).write_bytes(body)
    timer = time.monotonic()
    try:
        if now() >= deadline:
            raise RuntimeError("Model cutoff")
        response = session.request(
            "POST" if body else "GET",
            r["endpoint"],
            data=body,
            timeout=(8, 65),
            allow_redirects=False,
        )
        r["http_status"] = response.status_code
        r["request_id"] = response.headers.get("x-request-id") or response.headers.get(
            "x-ds-trace-id"
        )
        data = response.json()
        if response.status_code != 200:
            r["status"] = "http_error"
            r["error_type"] = str((data.get("error") or {}).get("type", "http_error"))[:65]
        elif not body:
            r["status"] = "ok" if MODEL in {m["id"] for m in data["data"]} else "model_unavailable"
            r["known_cost_usd"] = 0
            persist(WORK / "models.json", data)
        else:
            u = data.get("usage") or {}
            c = data["choices"][0]
            r["model_returned"] = data.get("model")
            r["system_fingerprint"] = data.get("system_fingerprint")
            r["completion_id"] = data.get("id")
            r["finish_reason"] = c.get("finish_reason")
            r["usage"] = {
                k: u.get(k)
                for k in (
                    "prompt_tokens",
                    "prompt_cache_hit_tokens",
                    "prompt_cache_miss_tokens",
                    "completion_tokens",
                    "total_tokens",
                )
            }
            r["reasoning_tokens_included"] = (u.get("completion_tokens_details") or {}).get(
                "reasoning_tokens"
            )
            r["known_cost_usd"], r["billing_band"] = from_usage(plan, u, start, now())
            a = action(c["message"], c.get("finish_reason"))
            r["action_kind"] = a["kind"]
            r["n_actions"] = len(a["actions"])
            r["status"] = "ok" if a["kind"] in ("tool_calls", "final") else a["kind"]
            if "flash" not in str(r["model_returned"]).lower():
                r["status"] = "unexpected_model"
            # Retain provider metadata and actual action, discard private model reasoning.
            persist(
                WORK / (ident + ".receipt.json"),
                {k: v for k, v in data.items() if k != "choices"} | {"action": a},
            )
    except (
        requests.RequestException,
        OSError,
        ValueError,
        KeyError,
        IndexError,
        RuntimeError,
    ) as e:
        r["status"] = "unsettled"
        r["error_type"] = type(e).__name__
    finally:
        r["finished_utc"] = now().isoformat()
        r["seconds"] = round(time.monotonic() - timer, 3)
        persist(LEDGER, rows)
    print(ident, r["status"], r.get("http_status"), r.get("known_cost_usd"), flush=True)
    return r["status"] == "ok"


def run():
    plan = read(PLAN / "probe_plan.json")
    if (
        sha((CODE / "src/search_ttl/agent/prompts.py").read_bytes()) != plan["system_source_hash"]
        or sha((ART / "experience/deepseek/finder.md").read_bytes()) != plan["manual_sha256"]
    ):
        raise ValueError("Official prompt/manual differs from frozen revision")
    with exclusive(), requests.Session() as session:
        if now() >= datetime.fromisoformat(read(PLAN / "plan.json")["no_new_model_after_utc"]):
            raise RuntimeError("Original authorization window closed")
        token = (ROOT / "api.txt").read_text(encoding="utf-8-sig").strip()
        if not re.fullmatch(r"sk-[A-Za-z0-9_-]+", token):
            raise ValueError("Unrecognized key format")
        socket.getaddrinfo("api.deepseek.com", 443, type=socket.SOCK_STREAM)
        session.mount("https://", HTTPAdapter(max_retries=0))
        session.headers.update(
            {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
        )
        if not send(session, plan, "M01", "model_list"):
            return
        if not send(session, plan, "F01", "format", form(plan)):
            return
        for s in plan["states"]:
            for arm in plan["arm_order"][s["id"]]:
                ident = s["id"] + "-" + arm
                send(session, plan, ident, "actor", form(plan, s, arm), s, arm)
                last = next(r for r in read(LEDGER) if r["call_id"] == ident)
                if (
                    last["status"] in ("unexpected_model", "http_error", "unsettled")
                    or last["known_cost_usd"] is None
                ):
                    return


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute-frozen-plan", action="store_true", required=True)
    parser.parse_args()
    run()
