"""Redact real receipts and account for shared work using interval unions."""

import time
from collections import Counter, defaultdict
from datetime import datetime
from functools import lru_cache

from common import jsonl
from fd4_tools import reader
from fd8_metrics import costs, length, overlap, quantile
from fd9_common import FD, P, R, digest, filehash, ledger_rows, lock, read, sha


def finance(records=None, *, destination=R):
    records = ledger_rows() if records is None else records
    if any(
        r["status"] in ("reserved", "unsettled", "identity_mismatch") for r in records
    ):
        raise RuntimeError("Open or unmatched payment")
    public = []
    fields = [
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
    ]
    groups = defaultdict(list)
    roles = defaultdict(list)
    for r in records:
        for kind in ("request", "response"):
            if r.get(kind + "_sha256"):
                assert (
                    filehash(FD / "http" / (r["id"] + "." + kind + ".json"))
                    == r[kind + "_sha256"]
                )
        if r["status"] == "ok":
            u = r["usage"]
            assert (
                u["total_tokens"] == u["prompt_tokens"] + u["completion_tokens"]
                and u["prompt_tokens"]
                == u["prompt_cache_hit_tokens"] + u["prompt_cache_miss_tokens"]
            )
        public.append({k: r[k] for k in fields if k in r})
        groups[r["phase"]].append(r)
        roles[r["kind"]].append(r)
    assert len(public) == len({r["id"] for r in public})
    provider_ids = [
        r["provider_request_sha256"] for r in public if r.get("provider_request_sha256")
    ]
    assert len(provider_ids) == len(set(provider_ids))
    jsonl(destination / "calls.redacted.jsonl", public)
    fin = {
        "total": costs(records),
        "by_phase": {k: costs(v) for k, v in groups.items()},
        "by_role": {k: costs(v) for k, v in roles.items()},
        "technical_requests": costs(
            [r for r in records if r["id"].endswith("-technical")]
        ),
        "unsettled_ids": [],
        "unique_provider_ids": len(provider_ids),
        "pricing_sha256": filehash(P / "prices.json"),
        "local_electricity_usd": None,
        "local_cost_note": "Hardware and electricity were not separately metered. Local search has no DeepSeek charge.",
    }
    lock(destination / "cost_summary.json", fin)
    return records, fin


def times(records):
    phases = [read(p) for p in sorted((FD / "system").glob("runtime-*.json"))]
    phases_by = defaultdict(list)
    for p in phases:
        phases_by[p["action"]].append(p)
    report = {}
    all_api = []
    all_search = []
    all_wait = []
    windows = []
    peaks = Counter()
    jobs = {}
    grade_bounds = []
    mono_epoch = time.time() - time.monotonic()
    for action, parts in phases_by.items():
        api = []
        search = []
        search_queue = []
        walls = []
        counts = Counter()
        for p in parts:
            end = datetime.fromisoformat(p["end"]).timestamp()
            walls.append((end - p["wall_seconds"], end))
            for lane, v in p["peak"].items():
                counts[lane] = max(counts[lane], v)
            for lane, ident, q, a, b in p["events"]:
                if lane == "api":
                    api.append((a, b))
                if lane == "search":
                    search.append((a, b))
                    search_queue.append(a - q)
                    jobs[(p["start"], a)] = (q, a, b, mono_epoch + b)
        for k, v in counts.items():
            peaks[k] = max(peaks[k], v)
        if action.startswith("grade") or action == "source-reserve":
            for r in records:
                if r.get("kind") in ("support", "grade") and r.get("end_utc"):
                    start = datetime.fromisoformat(r["start_utc"]).timestamp()
                    end = datetime.fromisoformat(r["end_utc"]).timestamp()
                    if any(lo <= start <= hi for lo, hi in walls):
                        grade_bounds.append((start, 1))
                        grade_bounds.append((end, -1))
        report[action] = {
            "invocations": len(parts),
            "wall_s": round(length(walls), 3),
            "api_active_union_s": round(length(api), 3),
            "api_seconds_summed": round(sum(b - a for a, b in api), 3),
            "api_search_overlap_s": round(overlap(api, search), 3),
            "search_active_union_s": round(length(search), 3),
            "search_queue_p50_s": quantile(search_queue, 0.5),
            "search_queue_p95_s": quantile(search_queue, 0.95),
            "peak": dict(counts),
        }
        all_api += api
        all_search += search
        all_wait += search_queue
        windows += walls
    n = pg = 0
    for _, delta in sorted(grade_bounds):
        n += delta
        pg = max(pg, n)
    stamps = [
        datetime.fromisoformat(r[k]).timestamp()
        for r in records
        for k in ("start_utc", "end_utc")
        if r.get(k)
    ]
    out = {
        "phases": report,
        "model_peak": peaks["api"],
        "search_peak": peaks["search"],
        "max_overlapping_grader_requests": pg,
        "search_events": len(all_search),
        "api_active_union_s": round(length(all_api), 3),
        "search_active_union_s": round(length(all_search), 3),
        "search_queue_p50_s": quantile(all_wait, 0.5),
        "search_queue_p95_s": quantile(all_wait, 0.95),
        "api_search_overlap_s": round(overlap(all_api, all_search), 3),
        "phase_wall_union_s": round(length(windows), 3),
        "first_to_last_provider_s": round(max(stamps) - min(stamps), 3),
        "plan_freeze_to_last_provider_s": round(
            max(stamps)
            - datetime.fromisoformat(read(P / "plan.json")["utc"]).timestamp(),
            3,
        ),
        "provider_seconds_summed_across_requests": round(
            sum(r.get("seconds", 0) for r in records), 3
        ),
        "clock": "Union within process-monotonic intervals, absolute actor wall and provider start/end. Sum of API waits is separately labeled.",
    }
    return out, jobs


def tool_metrics(runs, records, *, destination=R):
    tok = reader()[1]

    @lru_cache(maxsize=8192)
    def tokens(text):
        return len(tok.encode(text, add_special_tokens=False, verbose=False))

    by = defaultdict(list)
    for r in records:
        if r.get("run"):
            by[r["run"]].append(r)
    timing, jobs = times(records)
    # The shared scalar worker labels searches 'mcp'. Join only to unique duration/clock matches.
    # Files are atomically written immediately after scalar returns. Missing attribution stays unknown.
    unused = set(jobs)
    summary = {}
    pub = []
    claimed = 0
    for r in runs:
        rid = r["run"]
        seen = set()
        prior_turn = None
        wire = set()
        amount = Counter()
        waits = []
        elapsed = []
        for op in r["ops"]:
            p = FD / "receipts" / (op["id"] + ".json")
            rec = read(p)
            arg = rec["request"]
            assert (
                digest(rec) == op["receipt_sha256"]
                and sha(rec["text"].encode()) == op["visible_sha256"]
            )
            if prior_turn != op["turn"]:
                snapshot = frozenset(seen)
                prior_turn = op["turn"]
            assert (
                arg["seen_sha256"] == digest(sorted(snapshot))
                and digest(arg["call_id"]) == op["call_sha256"]
            )
            name = op["name"]
            n = tokens(rec["text"])
            amount[name + "_payload_tokens"] += n
            dt = queue = None
            if name == "search" and rec["ok"]:
                seen.update(str(d["docid"]) for d in rec["docs"])
                mtime = p.stat().st_mtime
                nearby = [
                    k
                    for k in unused
                    if abs(jobs[k][3] - mtime) < 1.5
                    and abs(jobs[k][2] - jobs[k][0] - op["seconds"]) < 0.45
                ]
                if len(nearby) == 1:
                    key = nearby[0]
                    q, a, b, _ = jobs[key]
                    queue = a - q
                    dt = b - a
                    unused.remove(key)
                    waits.append(queue)
                    elapsed.append(dt)
                    claimed += 1
            if name == "read_document" and rec["ok"]:
                assert rec["request"]["args"]["docid"] in snapshot and all(
                    x["allowed"] and x["id"] in snapshot for x in rec["accesses"]
                )
            if not rec["ok"]:
                amount["tool_errors"] += 1
            pub.append(
                {
                    **op,
                    "seen_sha256": arg["seen_sha256"],
                    "arg_keys": sorted(arg["args"]),
                    "doc_arg_sha256": digest(arg["args"]["docid"])
                    if "docid" in arg["args"]
                    else None,
                    "seen_at_turn_start": arg["args"].get("docid") in snapshot
                    if name == "read_document"
                    else None,
                    "page": arg["args"].get("page", 0)
                    if name == "read_document"
                    else None,
                    "payload_qwen_tokens": n,
                    "repeat_wire": op["visible_sha256"] in wire,
                    "queue_s": None if queue is None else round(queue, 4),
                    "scalar_s": None if dt is None else round(dt, 4),
                }
            )
            wire.add(op["visible_sha256"])
        paired = by[rid]
        actor = [x for x in paired if x["kind"] in ("actor", "terminal")]
        cumulative = 0
        firstwire = None
        seen_responses = {}
        for x in actor:
            req = read(FD / "http" / (x["id"] + ".request.json"))
            msgs = req["messages"]
            assert (
                sha(msgs[0]["content"].encode()) == r["system_sha256"]
                and msgs[0]["role"] == "system"
            )
            assert req["model"] == "deepseek-flash"
            assert req.get("reasoning_effort") == "low" and req["top_p"] == 0.95
            if x["kind"] == "actor":
                assert digest(req["tools"]) == r["schemas_sha256"]
            if firstwire is None and x["kind"] == "actor":
                firstwire = digest(msgs)
                assert firstwire == r["base_sha256"]
            for m in msgs:
                if m["role"] == "tool":
                    key = m["tool_call_id"]
                    if key not in seen_responses:
                        seen_responses[key] = tokens(m["content"])
                    cumulative += seen_responses[key]
        assert len(r["ops"]) == r["operations"] <= 50 and r["turns"] <= 50
        first_attempt = min([r["start_utc"], *(x["start_utc"] for x in actor)])
        resumed = first_attempt < r["start_utc"]
        wall = (
            (
                datetime.fromisoformat(r["end_utc"])
                - datetime.fromisoformat(first_attempt)
            ).total_seconds()
            if resumed
            else r["seconds"]
        )
        summary[rid] = {
            "engine_invocation_start_utc": r["start_utc"],
            "engine_invocation_seconds": r["seconds"],
            "start_utc": first_attempt,
            "seconds": round(wall, 4),
            "resumed_from_exact_receipts": resumed,
            "search_payload_tokens": amount["search_payload_tokens"],
            "read_payload_tokens": amount["read_document_payload_tokens"],
            "tool_errors": amount["tool_errors"],
            "cumulative_tool_context_qwen_tokens": cumulative,
            "search_queue_attributed": len(waits),
            "search_queue_unmatched": sum(
                o["name"] == "search" and o["ok"] for o in r["ops"]
            )
            - len(waits),
            "attributed_queue_seconds": round(sum(waits), 4),
            "queue_p50": quantile(waits, 0.5),
            "queue_p95": quantile(waits, 0.95),
            "actor": costs(actor),
            "first_actor_prompt_tokens": next(
                (
                    x["usage"]["prompt_tokens"]
                    for x in actor
                    if x["id"] in (rid + "-d01", rid + "-d01-technical")
                    and x.get("usage")
                ),
                None,
            ),
            "grading": costs([x for x in paired if x["kind"] in ("grade", "support")]),
            "actor_and_grading": costs(paired),
        }
    waits = [read(p) for p in (FD / "system/admission-events").glob("*.json")]
    timing.update(
        {
            "funding_wait_events": len(waits),
            "funding_wait_unique_ids": len({x["id"] for x in waits}),
            "funding_wait_seconds_summed": round(sum(x["seconds"] for x in waits), 4),
            "branches_reconstructed": sorted(
                k for k, s in summary.items() if s["resumed_from_exact_receipts"]
            ),
            "unique_single_request_refusals": sorted(
                {x["id"] for x in waits if x["reason"] == "single_unavailable"}
            ),
            "attributed_search_events": claimed,
            "calibration_wall_seconds_separate": read(FD / "system/ready.json")[
                "seconds"
            ],
            "unassigned_search_events": len(unused),
            "tool_rows": len(pub),
            "read_seconds_summed": round(
                sum(o["seconds"] for o in pub if o["name"] == "read_document"), 3
            ),
            "search_attribution": "Unique scalar event within 1.5 seconds of original receipt mtime and 0.45 seconds of operation elapsed. Unattributed per-task queue time remains missing. Aggregate queues use all scheduler events directly.",
        }
    )
    if destination is not None:
        jsonl(destination / "tool_calls.redacted.jsonl", pub)
        lock(destination / "runtime_metrics.json", timing)
    return summary, pub, timing
