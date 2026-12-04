"""Reconstruct wall-time coverage from immutable historical receipts, without importing agent or API code."""

import argparse
import hashlib
import heapq
import json
import sqlite3
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports/runtime_audit"


def read(p):
    return json.loads(p.read_bytes())


def utc(s):
    return datetime.fromisoformat(s).timestamp()


def iso(t):
    return datetime.fromtimestamp(t, UTC).isoformat()


def rnd(v):
    return round(v, 4)


def lines(p):
    return [json.loads(b) for b in p.read_bytes().splitlines() if b]


def dist(values):
    vals = sorted(values)
    if not vals:
        return {"n": 0}
    return {
        "n": len(vals),
        "p50": rnd(statistics.median(vals)),
        "p95": rnd(vals[max(0, (95 * len(vals) + 99) // 100 - 1)]),
        "max": rnd(vals[-1]),
    }


@dataclass
class Event:
    lo: float
    hi: float
    kind: str
    run: str = ""
    case: str = ""
    arm: str = ""
    phase: str = ""
    id: str = ""


def segments(events, lo, hi):
    start_end = defaultdict(Counter)
    for n, e in enumerate(events):
        a, b = max(e.lo, lo), min(e.hi, hi)
        if a < b:
            start_end[a][n] += 1
            start_end[b][n] -= 1
    start_end[lo]
    start_end[hi]
    running = {}
    prev = lo
    for t, changes in sorted(start_end.items()):
        if t > prev:
            yield prev, t, list(running.values())
        for n, change in changes.items():
            if change < 0:
                running.pop(n)
            else:
                running[n] = events[n]
        prev = t


def stats(events, lo, hi):
    hist = Counter()
    peak = cases = arms = 0
    for x, y, on in segments(events, lo, hi):
        hist[len(on)] += y - x
        peak = max(peak, len(on))
        cases = max(cases, len({e.case for e in on if e.case}))
        by = defaultdict(set)
        for e in on:
            if e.case and e.arm:
                by[e.case].add(e.arm)
        arms = max([arms, *map(len, by.values())])
    work = sum(n * t for n, t in hist.items())
    busy = sum(t for n, t in hist.items() if n)
    return {
        "n": len(events),
        "sum_s": rnd(work),
        "union_s": rnd(busy),
        "peak": peak,
        "two_or_more_s": rnd(sum(t for n, t in hist.items() if n >= 2)),
        "time_weighted_concurrency_over_window": rnd(work / (hi - lo)),
        "mean_when_active": rnd(work / busy) if busy else None,
        "distinct_cases_at_once": cases,
        "same_case_distinct_arms": arms,
        "seconds_at_concurrency": {str(k): rnd(v) for k, v in sorted(hist.items())},
        "duration_s": dist([e.hi - e.lo for e in events]),
    }


def ledger(stage):
    path = (
        ROOT
        / ".local"
        / stage
        / ("ledger/attempts.sqlite" if stage == "fd5" else "system/ledger.sqlite")
    )
    table = "attempts" if stage == "fd5" else "records"
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        return [
            json.loads(x[0])
            for x in db.execute(f"SELECT value FROM {table} ORDER BY rowid")
        ]
    finally:
        db.close()


def category(kind):
    if kind in ("actor", "terminal"):
        return "actor"
    if kind in ("grade", "support", "judge"):
        return "grading"
    if kind in ("plan", "check"):
        return "improvement_plan"
    if kind in ("propose", "proposal"):
        return "improvement_proposal"
    if kind == "review":
        return "improvement_review"
    if kind == "diagnosis_audit":
        return "independent_audit"
    if kind == "format":
        return "format"
    raise ValueError(kind)


def load_stage(st):
    home = ROOT / ".local" / st
    report = ROOT / "reports" / st
    old = st == "fd5"
    rows = ledger(st)
    api = []
    tools = []
    cal = []
    runs = []
    queries = []
    admit = []
    unplaced = []
    validated = Counter()
    op_times = defaultdict(list)
    for p in sorted((home / "runs").glob("*.trajectory.json" if old else "*.json")):
        r = read(p)
        runs.append(
            Event(
                utc(r["start_utc"]),
                utc(r["end_utc"]),
                "run",
                r.get("run", r.get("rid", "")),
                r.get("case", ""),
                r.get("arm", ""),
                r.get(
                    "phase", "main" if not r.get("arm", "").startswith("L") else "local"
                ),
            )
        )
    run_by = {e.run: e for e in runs}
    for r in rows:
        kind = r["kind"]
        phase = r.get("phase", "")
        ident = r["id"]
        rid = r.get("run", "")
        if old and r.get("case"):
            rid = r["case"] + "-" + r["arm"]
        a, b = utc(r["start_utc"]), utc(r["finished_utc"] if old else r["end_utc"])
        if old and kind != "http":
            ev = Event(
                a, b, kind, rid, r.get("case", ""), r.get("arm", ""), phase, ident
            )
            (cal if phase == "calibration" else tools).append(ev)
            op_times[kind].append(r["latency_seconds"])
            if kind == "search" and phase != "calibration":
                queries.append(
                    (rid, r["turn"], r["query_sha256"], r.get("visible_sha256"))
                )
            continue
        # Independent raw API verification. Never print or publish message bodies.
        for suffix, key in (
            ("request", "request_sha256"),
            ("response", "private_response_sha256" if old else "response_sha256"),
        ):
            raw = home / "http" / (ident + "." + suffix + ".json")
            assert hashlib.sha256(raw.read_bytes()).hexdigest() == r[key]
        cat = category(r["purpose"] if old else kind)
        ev = Event(
            a,
            b,
            cat,
            rid,
            r.get("case", ""),
            r.get("arm", ""),
            run_by[rid].phase if rid in run_by and cat == "grading" else phase,
            ident,
        )
        api.append(ev)
        if not old:
            admit.append(max(0, r["seconds"] - (b - a)))
    api_ids = {v.id: v for v in api}
    if not old:
        raw_runs = {p.stem: read(p) for p in (home / "runs").glob("*.json")}

        def actual(k):
            return api_ids.get(k + "-technical") or api_ids.get(k)

        for f in sorted((home / "ops").glob("*.json")):
            op = read(f)
            rid = op["run"]
            ident = op["id"]
            r = raw_runs[rid]
            rec_path = home / "receipts" / (ident + ".json")
            rec = read(rec_path)
            body = json.dumps(
                rec, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode()
            assert hashlib.sha256(body).hexdigest() == op["receipt_sha256"]
            sec = op["seconds"]
            assert sec == rec["seconds"]
            # Receipt JSON is persisted immediately after the timed operation. Check placement against
            # the provider reply that initiated the operation and the next real model request.
            b = rec_path.stat().st_mtime
            a = b - sec
            t = op["turn"]
            current = next((d for d in r["decisions"] if d["turn"] == t), None)
            dec = actual(current["id"]) if current and not current["fixed"] else None
            lo = dec.hi if dec else utc(r["start_utc"])
            nxt = next(
                (v for v in r["decisions"] if v["turn"] > t and not v["fixed"]), None
            )
            after = actual(nxt["id"]) if nxt else actual(rid + "-close")
            upper = after.lo if after else utc(r["end_utc"])
            kind = (
                "search"
                if op["name"] == "search"
                else "read"
                if (
                    op.get("implementation") == "reference_or_inherited_read"
                    or (
                        "implementation" not in op
                        and op["name"] == "read_document"
                        and "tokens" in rec
                        and "code_sha256" not in rec
                    )
                )
                else "sandbox_tool"
            )
            op_times[kind].append(sec)
            if a >= lo - 0.3 and b <= upper + 0.3:
                validated["within_decision_bounds"] += 1
                tools.append(
                    Event(a, b, kind, rid, op["case"], op["arm"], op["phase"], ident)
                )
            else:
                unplaced.append(
                    {
                        "id": ident,
                        "seconds": sec,
                        "outside_s": rnd(max(lo - a, b - upper, 0)),
                    }
                )
            if kind == "search":
                q = rec["request"]["args"]["query"]
                queries.append(
                    (
                        rid,
                        t,
                        hashlib.sha256(q.encode()).hexdigest(),
                        op["visible_sha256"],
                    )
                )
        if unplaced:
            raise ValueError(
                "Tool receipt timestamps no longer match their decision boundaries. "
                "Use --check-timeline with the archived timestamps."
            )
        ready = read(home / "system/ready.json")
        b = utc(ready["time"])
        cal.append(Event(b - ready["seconds"], b, "search", phase="calibration"))
    lo = utc(read(home / "system/server.json")["start_utc"])
    hi = utc(read(home / "system/service_end.json")["end_utc"])
    assert all(lo - 0.5 <= e.lo <= e.hi <= hi + 0.5 for e in [*api, *tools, *cal])
    by_group = {
        k: stats(v, lo, hi)
        for k, v in (
            ("api", api),
            ("search", [e for e in tools + cal if e.kind == "search"]),
            ("read_or_tool", [e for e in tools if e.kind != "search"]),
            ("active_runs", runs),
        )
    }
    masks = Counter()
    gaps = []
    local = tools + cal
    for a, b, ev in segments(api + local, lo, hi):
        api_active = any(e.kind not in ("search", "read", "sandbox_tool") for e in ev)
        tool_active = any(e.kind in ("search", "read", "sandbox_tool") for e in ev)
        key = {
            (False, False): "unattributed",
            (True, False): "api_only",
            (False, True): "local_only",
            (True, True): "both",
        }[api_active, tool_active]
        masks[key] += b - a
        if not ev:
            gaps.append((a, b))
    groups = defaultdict(list)
    phases = defaultdict(list)
    for e in api:
        groups[e.kind].append(e)
        phases[e.phase].append(e)
    duplicate = defaultdict(list)
    batch = Counter()
    for rid, t, q, result in queries:
        duplicate[rid, q].append(result)
        batch[rid, t] += 1
    repeated = sum(len(v) - 1 for v in duplicate.values())
    verified = sum(
        len(v) - 1 for v in duplicate.values() if len(set(v)) == 1 and None not in v
    )
    diagnostics = {}
    if st == "fd6":
        ds = lines(report / "diagnostic_operations.redacted.jsonl")
        diagnostics = {
            "inspections": len(ds),
            "unique_executed": sum(
                bool(v["executed"] and not v["reused_receipt"]) for v in ds
            ),
            "directly_timed_nonreused_s": rnd(
                sum(
                    v["execution_seconds"] or 0
                    for v in ds
                    if v["executed"] and not v["reused_receipt"]
                )
            ),
        }
    if st == "fd7":
        aa = lines(report / "diagnosis_attempts.redacted.jsonl")
        replay = lines(report / "replay_events.redacted.jsonl")
        diagnostics = {
            "candidate_slots": len(aa),
            "inspection_steps": dict(Counter(x["check"] for x in aa)),
            "timed_inspections": sum(
                x["inspection_seconds_if_recorded"] is not None for x in aa
            ),
            "timed_inspection_s": rnd(
                sum(x["inspection_seconds_if_recorded"] or 0 for x in aa)
            ),
            "offline_router_invocations": sum(len(x["routes"]) for x in replay),
            "offline_router_sum_s": rnd(
                sum(v["seconds"] for x in replay for v in x["routes"])
            ),
            "candidate_wall_sum_s": rnd(sum(x["wall_seconds"] for x in aa)),
        }
    # Historical client wait includes any residence in the single retrieval queue.
    searches = sorted((e for e in tools if e.kind == "search"), key=lambda e: e.lo)
    pending = []
    queue_wait = defaultdict(list)
    for e in searches:
        while pending and pending[0] <= e.lo:
            heapq.heappop(pending)
        queue_wait[len(pending) + 1].append(e.hi - e.lo)
        heapq.heappush(pending, e.hi)
    global_queries = defaultdict(list)
    for rid, t, q, result_hash in queries:
        global_queries[q].append(result_hash)
    result = {
        "service_window": {"start": iso(lo), "end": iso(hi), "seconds": rnd(hi - lo)},
        "groups": by_group,
        "disjoint_wall_s": {k: rnd(v) for k, v in masks.items()},
        "api_by_kind": {k: stats(v, lo, hi) for k, v in groups.items()},
        "api_by_phase": {
            k: stats(v, min(e.lo for e in v), max(e.hi for e in v))
            for k, v in phases.items()
        },
        "status": dict(
            Counter(
                r.get("http_status", r.get("http_code", r["status"]))
                for r in rows
                if not old or r["kind"] == "http"
            )
        ),
        "admission_proxy_s": (
            {"sum": rnd(sum(admit)), **dist(admit)} if admit else None
        ),
        "recorded_api_callable_sum_s": rnd(
            sum(r["seconds"] for r in rows if not old or r["kind"] == "http")
        ),
        "recorded_local_operation_s": {
            k: {"sum": rnd(sum(v)), **dist(v)} for k, v in op_times.items()
        },
        "calibration_n": len(cal),
        "placed_actor_tool_intervals": len(tools),
        "unplaced": unplaced,
        "timestamp_checks": dict(validated),
        "first_load_wall_s": rnd(
            utc(read(home / "system/loaded.json")["loaded_utc"]) - lo
        ),
        "last_api_to_service_end_s": rnd(hi - max(e.hi for e in api)),
        "largest_unattributed_gaps": [
            {"start": iso(a), "end": iso(b), "seconds": rnd(b - a)}
            for a, b in sorted(gaps, key=lambda p: p[1] - p[0], reverse=True)[:8]
        ],
        "query_reuse": {
            "actor_searches": len(queries),
            "within_run_repeat_occurrences": repeated,
            "archived_identical_within_run_repeats": verified,
            "within_run_distinct_group_inconsistent": sum(
                len(set(v)) > 1 for v in duplicate.values()
            ),
            "multi_search_turns": sum(v > 1 for v in batch.values()),
            "searches_in_multi_search_turns": sum(v for v in batch.values() if v > 1),
            "turn_sizes": dict(sorted(Counter(batch.values()).items())),
        },
        "diagnostic_operations": diagnostics,
        "run_phases": {
            k: stats(v, min(e.lo for e in v), max(e.hi for e in v))
            for k, v in (
                (key, [e for e in runs if e.phase == key])
                for key in sorted({r.phase for r in runs})
            )
        },
    }
    result["search_client_latency_by_outstanding_at_entry"] = {
        str(n): dist(v) for n, v in sorted(queue_wait.items())
    }
    result["query_reuse"]["any_run_repeat_occurrences"] = sum(
        len(v) - 1 for v in global_queries.values()
    )
    result["query_reuse"]["any_run_identical_archived_repeats"] = sum(
        len(v) - 1
        for v in global_queries.values()
        if len(set(v)) == 1 and None not in v
    )
    declared = read(report / "cost_summary.json")
    assert len(api) == (declared["http_attempts"] if old else declared["total"]["http"])
    if not old:
        assert sum(declared["task_tools"].values()) == len(tools) + len(unplaced)
    assert len({e.id for e in api}) == len(api)
    assert abs(sum(masks.values()) - (hi - lo)) < 0.01
    assert abs(by_group["api"]["union_s"] - masks["api_only"] - masks["both"]) < 0.01
    result["verified_raw_http_pairs"] = len(api)
    result["local_receipt_sha256_checks"] = (
        0 if old else sum(len(v) for v in op_times.values())
    )
    return result, api, tools, cal


def as_chain(events, lo, hi):
    chain = []
    for x, y, active in segments(events, lo, hi):
        assert len(active) <= 1 or (y - x) < 0.3
        kind = "local_misc"
        if active:
            e = active[0]
            kind = (
                "retriever"
                if e.kind == "search"
                else "local_misc"
                if e.kind in ("read", "sandbox_tool")
                else "api"
            )
        if chain and chain[-1][0] == kind:
            chain[-1] = (kind, chain[-1][1] + y - x)
        else:
            chain.append((kind, y - x))
    return chain


def session_chains(api, tools):
    home = ROOT / ".local/fd7/learning"
    seen = defaultdict(list)
    for p in home.glob("*.outcome.json"):
        z = read(p)
        seen[z["case"], z["repeat"], z["arm"]].append(z)
    chains = {}
    for (c, n, a), rr in seen.items():
        rr.sort(key=lambda r: r["slot"])
        lo = utc(rr[0]["start_utc"])
        hi = utc(rr[-1]["end_utc"])
        prefix = f"{c}-{a}{n}-"
        events = [
            e
            for e in api + tools
            if e.run.startswith(prefix) and e.kind != "independent_audit"
        ]
        chain = as_chain(events, lo, hi)
        chains[c, n, a] = (lo, hi, chain)
    return chains


def simulate(chains, workers, slowdown):
    # Launch in preregistered order. Each session preserves its full measured dependency chain.
    events = []
    free = {"api": [0.0] * 4, "retriever": [0.0]}
    next_job = 0
    order = 0
    end = 0.0

    def push(t, j, step):
        nonlocal order
        heapq.heappush(events, (t, order, j, step))
        order += 1

    for j in range(min(workers, len(chains))):
        push(0, j, 0)
        next_job += 1
    while events:
        t, _, j, step = heapq.heappop(events)
        if step == len(chains[j]):
            end = max(end, t)
            if next_job < len(chains):
                push(t, next_job, 0)
                next_job += 1
            continue
        lane, duration = chains[j][step]
        if lane in free:
            available = heapq.heappop(free[lane])
            t = max(t, available)
            finish = t + duration * slowdown
            heapq.heappush(free[lane], finish)
        else:
            finish = t + duration
        push(finish, j, step + 1)
    return end


def simulations(api, tools):
    cc = session_chains(api, tools)
    orders = read(ROOT / "protocol/fd7/plan.json")["orders"]
    batches = [
        [cc[c, n, a][2] for a in order]
        for c in ("F04", "T07")
        for n, order in enumerate(orders[c], 1)
    ]
    actual = max(x[1] for x in cc.values()) - min(x[0] for x in cc.values())
    wall = read(ROOT / "reports/fd7/closure.json")["protocol_to_service_end_seconds"]
    out = []
    for k, slow in ((1, 1), (2, 1), (3, 1), (2, 1.2), (3, 1.2)):
        value = sum(simulate(bb, k, slow) for bb in batches)
        out.append(
            {
                "active_sessions": k,
                "resource_duration_factor": slow,
                "learning_seconds": rnd(value),
                "whole_stage_seconds_other_phases_fixed": rnd(wall - actual + value),
                "scenario_speedup": rnd(wall / (wall - actual + value)),
            }
        )
    assert abs(out[0]["learning_seconds"] - actual) < 1
    return {
        "historical_learning_wall_s": rnd(actual),
        "historical_full_wall_s": wall,
        "order": "retain source and repeat barriers, release arms in frozen order",
        "api_slots": 4,
        "retriever_slots": 1,
        "scenarios": out,
    }


def parallel_pairs(st, api, tools):
    """Same released branches and same observed outcomes. Include grading in each branch span."""
    home = ROOT / ".local" / st
    groups = defaultdict(list)
    for p in sorted(
        (home / "runs").glob("*.trajectory.json" if st == "fd5" else "*.json")
    ):
        r = read(p)
        rid = r.get("rid", r.get("run", ""))
        if st == "fd5":
            if r["arm"] not in ("A", "B", "C"):
                continue
            group = r["case"]
        else:
            if r["phase"] not in ("future_control", "future_candidate"):
                continue
            group = rid.split("-future")[0]
        ev = [e for e in api + tools if e.run == rid]
        lo = utc(r["start_utc"])
        hi = max(utc(r["end_utc"]), max((e.hi for e in ev), default=0))
        groups[group].append((lo, hi, as_chain(ev, lo, hi)))
    data = []
    for key, v in sorted(groups.items()):
        v.sort(key=lambda tup: tup[0])
        assert len(v) == (3 if st == "fd5" else 2)
        assert all(v[i][1] <= v[i + 1][0] + 0.25 for i in range(len(v) - 1))
        data.append(
            {
                "group": key,
                "serial_s": rnd(v[-1][1] - v[0][0]),
                "concurrent_s": rnd(simulate([t[2] for t in v], len(v), 1)),
            }
        )
    return {
        "groups": data,
        "serial_s": rnd(sum(x["serial_s"] for x in data)),
        "concurrent_s": rnd(sum(x["concurrent_s"] for x in data)),
        "api_slots": 4,
        "retriever_slots": 1,
    }


def check_archived_timeline():
    """Recalculate coverage with an independent sweep using only the two published files."""
    report = read(OUT / "historical_metrics.json")
    events = lines(OUT / "timeline.redacted.jsonl")
    for stage in ("fd5", "fd6", "fd7"):
        summary = report[stage]
        stage_events = [e for e in events if e["stage"] == stage]
        assert len(stage_events) == len({e["logical_id"] for e in stage_events})
        changes = defaultdict(Counter)
        for field in ("start", "end"):
            changes[utc(summary["service_window"][field])]
        counts = Counter()
        for entry in stage_events:
            category = entry["category"]
            kind = (
                "search"
                if category == "search"
                else "read_or_tool"
                if category in ("read", "sandbox_tool")
                else "api"
            )
            counts[kind] += 1
            changes[utc(entry["start_utc"])][kind] += 1
            changes[utc(entry["end_utc"])][kind] -= 1
        times = sorted(changes)
        active = Counter()
        summed, covered, peak, masks = Counter(), Counter(), Counter(), Counter()
        mask_names = ("unattributed", "api_only", "local_only", "both")
        for start, end in pairwise(times):
            active.update(changes[start])
            duration = end - start
            for kind in counts:
                assert active[kind] >= 0
                peak[kind] = max(peak[kind], active[kind])
                summed[kind] += duration * active[kind]
                if active[kind]:
                    covered[kind] += duration
            local_active = active["search"] + active["read_or_tool"] > 0
            index = int(active["api"] > 0) + 2 * int(local_active)
            masks[mask_names[index]] += duration
        active.update(changes[times[-1]])
        assert not any(active.values())
        for kind, n in counts.items():
            group = summary["groups"][kind]
            assert (n, peak[kind]) == (group["n"], group["peak"])
            assert abs(summed[kind] - group["sum_s"]) < 0.01
            assert abs(covered[kind] - group["union_s"]) < 0.01
        assert abs(sum(masks.values()) - summary["service_window"]["seconds"]) < 0.01
        for key in mask_names:
            assert abs(masks[key] - summary["disjoint_wall_s"].get(key, 0)) < 0.01
        print(
            f"{stage}: {len(stage_events)} events, peak API concurrency {peak['api']}"
        )


def rebuild():
    output = {}
    timeline = []
    for stage in ("fd5", "fd6", "fd7"):
        summary, api, tools, calibration = load_stage(stage)
        for events, source in (
            (api, "ledger"),
            (
                tools,
                "ledger" if stage == "fd5" else "duration_and_verified_receipt_mtime",
            ),
            (
                calibration,
                "ledger" if stage == "fd5" else "ready_time_and_recorded_duration",
            ),
        ):
            for e in events:
                timeline.append(
                    {
                        "stage": stage,
                        "logical_id": e.id or "calibration",
                        "category": e.kind,
                        "run": e.run,
                        "case": e.case,
                        "arm": e.arm,
                        "phase": e.phase,
                        "start_utc": iso(e.lo),
                        "end_utc": iso(e.hi),
                        "clock_source": source,
                    }
                )
        output[stage] = summary
        if stage in ("fd5", "fd7"):
            output[stage + "_independent_branch_simulation"] = parallel_pairs(
                stage, api, tools
            )
        if stage == "fd7":
            output["fd7_schedule_simulation"] = simulations(api, tools)
    OUT.mkdir(exist_ok=True, parents=True)
    with (OUT / "timeline.redacted.jsonl").open(
        "w", encoding="utf8", newline="\n"
    ) as f:
        for event in sorted(
            timeline, key=lambda e: (e["stage"], e["start_utc"], e["logical_id"])
        ):
            f.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")
    (OUT / "historical_metrics.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n",
        encoding="utf8",
        newline="\n",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check-timeline",
        action="store_true",
        help="verify timing and concurrency from the redacted files only",
    )
    if parser.parse_args().check_timeline:
        check_archived_timeline()
    else:
        rebuild()
