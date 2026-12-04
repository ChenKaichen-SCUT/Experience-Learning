"""Count actual provider usage and interval unions. Historical simulated tokens never enter this ledger."""

import json
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal

from common import jsonl
from fd4_tools import reader
from fd8_common import FD, P, R, array, digest, filehash, read, sha
from fd8_tools import unbox


def rows():
    with sqlite3.connect(
        (FD / "system/ledger.sqlite").resolve().as_uri() + "?mode=ro", uri=True
    ) as con:
        return [
            json.loads(x[0])
            for x in con.execute("SELECT value FROM records ORDER BY rowid")
        ]


def union(intervals):
    blocks = []
    for a, b in sorted(intervals):
        if b < a:
            raise ValueError("Negative duration")
        if blocks and a <= blocks[-1][1]:
            blocks[-1][1] = max(b, blocks[-1][1])
        else:
            blocks.append([a, b])
    return blocks


def length(intervals):
    return sum(b - a for a, b in union(intervals))


def overlap(a, b):
    aa, bb = union(a), union(b)
    i = j = 0
    seconds = 0
    while i < len(aa) and j < len(bb):
        start = max(aa[i][0], bb[j][0])
        stop = min(aa[i][1], bb[j][1])
        seconds += max(0, stop - start)
        if aa[i][1] < bb[j][1]:
            i += 1
        else:
            j += 1
    return seconds


def quantile(values, p):
    if not values:
        return None
    seq = sorted(values)
    idx = (len(seq) - 1) * p
    lo = int(idx)
    return round(seq[lo] + (seq[min(len(seq) - 1, lo + 1)] - seq[lo]) * (idx - lo), 4)


def costs(records):
    usage = Counter()
    lo = hi = Decimal(0)
    native = defaultdict(Decimal)
    for r in records:
        for k in (
            "prompt_tokens",
            "completion_tokens",
            "total_tokens",
            "prompt_cache_hit_tokens",
            "prompt_cache_miss_tokens",
        ):
            usage[k] += r.get("usage", {}).get(k, 0)
        if r.get("cost_interval_usd"):
            a, b = r["cost_interval_usd"]
            lo += Decimal(str(a))
            hi += Decimal(str(b))
        for k in ("cost_usd", "cost_cny"):
            if r.get(k) is not None:
                native[k] += Decimal(str(r[k]))
    return {
        "requests": len(records),
        "settled_ok": sum(r["status"] == "ok" for r in records),
        "statuses": dict(Counter(r["status"] for r in records)),
        "usd_interval": [float(lo), float(hi)],
        "usage": dict(usage),
        "same_band_charges": {k: float(v) for k, v in native.items()},
    }


def ledger(records):
    fields = (
        "id",
        "kind",
        "case",
        "arm",
        "run",
        "phase",
        "start_utc",
        "end_utc",
        "seconds",
        "status",
        "http_status",
        "model",
        "fingerprint",
        "finish",
        "request_sha256",
        "response_sha256",
        "provider_request_sha256",
        "usage",
        "cost_usd",
        "cost_cny",
        "cost_interval_usd",
    )
    for r in records:
        req = FD / "http" / (r["id"] + ".request.json")
        assert filehash(req) == r["request_sha256"]
        if r.get("response_sha256"):
            assert (
                filehash(FD / "http" / (r["id"] + ".response.json"))
                == r["response_sha256"]
            )
        if r["status"] == "ok":
            assert (
                r["usage"]["prompt_tokens"] + r["usage"]["completion_tokens"]
                == r["usage"]["total_tokens"]
            )
    jsonl(
        R / "calls.redacted.jsonl",
        [{k: r[k] for k in fields if k in r} for r in records],
    )

    def stage(r):
        if r["kind"] == "gate_review":
            return "reserve_gate"
        run = r.get("run") or ""
        return next(
            (
                p
                for p in ("bundle-base", "bundle-text", "reserve", "local", "core")
                if run.startswith(p + "-")
            ),
            r.get("phase", "other"),
        )

    by = defaultdict(list)
    roles = defaultdict(list)
    for r in records:
        by[stage(r)].append(r)
        roles[r["kind"]].append(r)
    return {
        "total": costs(records),
        "by_study_phase": {k: costs(v) for k, v in by.items()},
        "by_role": {k: costs(v) for k, v in roles.items()},
        "explicit_technical_retries": costs(
            [r for r in records if r["id"].endswith("-technical")]
        ),
        "offline_new_paid_requests": 0,
        "prior_provider_tokens_billed_in_fd8": 0,
        "unsettled_ids": [
            r["id"] for r in records if r["status"] in ("unsettled", "reserved")
        ],
        "provider_id_count": len(
            {
                r.get("provider_request_sha256")
                for r in records
                if r.get("provider_request_sha256")
            }
        ),
    }


def tool_stats(runs, records):
    _, tok = reader()
    cache = {}
    ops = []
    stats = {}

    def nt(s):
        h = sha(s.encode())
        if h not in cache:
            cache[h] = len(tok.encode(s, add_special_tokens=False, verbose=False))
        return cache[h]

    by = defaultdict(list)
    for row in records:
        if row.get("run") and row["kind"] in ("actor", "terminal"):
            by[row["run"]].append(row)
    for r in runs:
        read_tokens = search_tokens = denied_tokens = err = 0
        previous = set()
        for z in r["ops"]:
            path = FD / "receipts" / (z["id"] + ".json")
            rec = read(path)
            assert (
                digest(rec) == z["receipt_sha256"]
                and sha(rec["text"].encode()) == z["visible_sha256"]
            )
            v = unbox(rec["text"])
            sqlerr = (
                not rec["ok"]
                or (isinstance(v, str) and v.startswith("ERROR:"))
                or (isinstance(v, dict) and "error" in v)
            )
            n = nt(rec["text"])
            if isinstance(v, dict) and v.get("error") == "unregistered_tool":
                denied_tokens += n
            elif z["name"] == "search":
                search_tokens += n
            else:
                read_tokens += n
            err += int(sqlerr)
            mark = z["visible_sha256"]
            ops.append(
                {
                    **z,
                    "seen_sha256": rec["request"]["seen_sha256"],
                    "wire_bytes": len(rec["text"].encode()),
                    "payload_qwen_tokens": n,
                    "semantic_error": bool(sqlerr),
                    "repeat_wire": mark in previous,
                    "native_truncation": (
                        "[truncated" in rec["text"].lower()
                        or isinstance(v, dict)
                        and any(
                            v.get(k) is True
                            for k in (
                                "truncated",
                                "truncated_matches",
                                "truncated_percent_contexts",
                            )
                        )
                    ),
                    "authorized_doc_hashes": [
                        digest(x["id"]) for x in rec.get("accesses", []) if x["allowed"]
                    ],
                    "denied_doc_count": sum(
                        not x["allowed"] for x in rec.get("accesses", [])
                    ),
                    "document_arg_sha256": digest(rec["request"]["args"]["docid"])
                    if "docid" in rec["request"]["args"]
                    else None,
                    "arg_keys": sorted(rec["request"]["args"]),
                    "native_code_sha256": rec.get("code_sha256"),
                }
            )
            previous.add(mark)
        repeated = sum(
            nt(m["content"])
            for row in by[r["run"]]
            for m in read(FD / "http" / (row["id"] + ".request.json"))["messages"]
            if m["role"] == "tool"
        )
        stats[r["run"]] = {
            "unregistered_feedback_tokens": denied_tokens,
            "read_payload_tokens": read_tokens,
            "search_payload_tokens": search_tokens,
            "cumulative_tool_context_qwen_tokens": repeated,
            "semantic_tool_errors": err,
        }
    jsonl(R / "tool_calls.redacted.jsonl", ops)
    return stats, ops


def runtime(stats, ops, records):
    phases = [read(p) for p in sorted((FD / "system").glob("runtime-*.json"))]
    by = defaultdict(list)
    for p in phases:
        by[p["action"]].append(p)
    out = {}
    all_api = []
    all_search = []
    queues = []
    peak = Counter()
    total_window = []
    for phase, ps in by.items():
        api = []
        search = []
        wait = []
        grad = []
        wall = []
        localpeak = Counter()
        for p in ps:
            end = datetime.fromisoformat(p["end"]).timestamp()
            wall.append((end - p["wall_seconds"], end))
            for lane, x in p["peak"].items():
                localpeak[lane] = max(localpeak[lane], x)
            for lane, ident, q, a, b in p["events"]:
                if lane == "search":
                    search.append((a, b))
                    wait.append(a - q)
                if lane == "api":
                    api.append((a, b))
                if lane == "grade":
                    grad.append((a, b))
        for k, v in localpeak.items():
            peak[k] = max(peak[k], v)
        queues += wait
        all_api += api
        all_search += search
        total_window += wall
        out[phase] = {
            "invocations": len(ps),
            "wall_s": round(length(wall), 3),
            "peaks": dict(localpeak),
            "api_active_union_s": round(length(api), 3),
            "api_slot_events": len(api),
            "search_active_s": round(length(search), 3),
            "search_slot_events": len(search),
            "api_search_overlap_s": round(overlap(api, search), 3),
            "grade_active_union_s": round(length(grad), 3),
            "search_queue_p50_s": quantile(wait, 0.5),
            "search_queue_p95_s": quantile(wait, 0.95),
        }
    stamp = lambda s: datetime.fromisoformat(s).timestamp()
    start = min(stamp(r["start_utc"]) for r in records)
    end = max(stamp(r.get("end_utc", r["start_utc"])) for r in records)
    fresh = sum(k.startswith(("core-", "reserve-")) for k in stats)
    fresh_hours = (
        sum(v["wall_s"] for k, v in out.items() if k in ("core", "reserve")) / 3600
    )
    return {
        "phases": out,
        "plan_freeze_to_last_provider_s": round(
            end - stamp(read(P / "plan.json")["utc"]), 3
        ),
        "first_to_last_provider_s": round(end - start, 3),
        "phase_wall_union_s": round(length(total_window), 3),
        "model_peak": peak["api"],
        "search_peak": peak["search"],
        "grader_peak": peak["grade"],
        "search_queue_p50_s": quantile(queues, 0.5),
        "search_queue_p95_s": quantile(queues, 0.95),
        "api_search_overlap_s": round(overlap(all_api, all_search), 3),
        "api_active_union_s": round(length(all_api), 3),
        "provider_seconds_summed_across_requests": round(
            sum(r.get("seconds", 0) for r in records), 3
        ),
        "search_active_s": round(length(all_search), 3),
        "search_slot_events": len(all_search),
        "offline_native_tool_seconds_summed": round(
            sum(
                r["seconds"]
                for name in ("offline_calls.redacted.jsonl", "offline_replay.jsonl")
                for r in array(R / name)
            ),
            3,
        ),
        "sum_native_read_seconds": round(
            sum(x["seconds"] for x in ops if x["name"] != "search"), 3
        ),
        "completed_fresh_branches_per_actor_phase_hour": round(fresh / fresh_hours, 3)
        if fresh_hours
        else None,
        "paid_serial_counterfactual": "not measured",
        "clock": "API/search/grade event intervals are measured in coordinator monotonic time; start-to-end wall includes phase transitions. No summed request time claimed as wall.",
    }
