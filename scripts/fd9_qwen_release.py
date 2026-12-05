"""Redacted FD9-Qwen publications and dependency-free release verification."""

import json
import hashlib
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "protocol/fd9_qwen"
R = ROOT / "reports/fd9_qwen"
A = ROOT / "assets/fd9_qwen"
WORK = ROOT / ".local/parallel_runs/fd9_qwen"
GU = "docs/FINDER_FD9_QWEN3_8B_LOCAL_MIGRATION_GUIDE.md"


def read(p):
    return json.loads(p.read_bytes())


def optional(p):
    return read(p) if p.is_file() else None


def lines(p):
    return [json.loads(x) for x in p.read_bytes().splitlines() if x]


def hashfile(p):
    h = hashlib.sha256()
    with p.open("rb") as inp:
        for b in iter(lambda: inp.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def rel(p):
    return p.relative_to(ROOT).as_posix()


def utc_seconds(stamp):
    return datetime.fromisoformat(stamp).timestamp()


def interval_union(rows):
    spans = sorted((utc_seconds(a), utc_seconds(b)) for a, b in rows if a and b)
    merged = []
    for a, b in spans:
        if b < a:
            raise ValueError("Clock ran backwards during a recorded interval")
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return round(sum(b - a for a, b in merged), 4)


def distribution(values):
    if not values:
        return {"n": 0, "min": None, "median": None, "max": None}
    return {
        "n": len(values),
        "min": min(values),
        "median": median(values),
        "max": max(values),
    }


def projection_metrics():
    system = WORK / "system"
    measurements = [read(f) for f in sorted(system.glob("telemetry-*.json"))]
    servers = []
    for f in sorted(system.glob("*.json")):
        if f.name.startswith(
            (
                "suite-",
                "diagnostic-",
                "profile-",
                "schedule-",
                "wiring-",
                "reflect-remaining-",
                "curate-",
                "freeze-assets-",
                "grade-calibration-",
                "evaluate-",
                "grade-new-",
                "analyze-",
            )
        ):
            v = read(f)
            if "actual_slot_context" in v:
                servers.append(
                    {
                        "receipt": f.stem,
                        "load_s": v["load_s"],
                        "context": v["actual_slot_context"],
                        "template_sha256": v["template_sha256"],
                    }
                )
    return measurements, servers


def public_calls():
    from fd9_qwen_model import records

    rows = records()
    attempts = []
    uri = (WORK / "system/local.sqlite").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        for i, n, start, end, status in db.execute(
            "SELECT id,attempt,started,ended,status FROM attempts ORDER BY rowid"
        ):
            attempts.append(
                {
                    "id": i,
                    "attempt": n,
                    "started": start,
                    "ended": end,
                    "status": status,
                }
            )
    history = defaultdict(list)
    for r in attempts:
        history[r["id"]].append({k: v for k, v in r.items() if k != "id"})
    for v in rows:
        i = v["id"]
        assert re.fullmatch(r"qwen-[A-Za-z0-9_-]+", i)
        assert (
            v["remote_api_cost"] == v["remote_requests"] == 0
            and v["backend"] == "local_llama_cpp"
        )
        req = WORK / "http" / (i + ".request.json")
        assert hashfile(req) == v["request_sha256"]
        if v.get("response_sha256"):
            assert (
                hashfile(WORK / "http" / (i + ".response.json")) == v["response_sha256"]
            )
        v["attempts"] = history[i]
        # Only receipt metadata, timestamps and aggregate timings leave the local machine.
    return rows


def runtime(calls):
    roles = defaultdict(list)
    for v in calls:
        roles[v["role"]].append(v)
    out = {}
    for role, items in roles.items():
        tt = [r.get("timings", {}) for r in items]
        pp = sum(x.get("prompt_ms", 0) for x in tt) / 1000
        dt = sum(x.get("predicted_ms", 0) for x in tt) / 1000
        out[role] = {
            "calls": len(items),
            "prompt_tokens": sum(
                r.get("usage", {}).get("prompt_tokens", 0) for r in items
            ),
            "generated_tokens": sum(
                r.get("usage", {}).get("completion_tokens", 0) for r in items
            ),
            "cache_tokens": sum(x.get("cache_n", 0) for x in tt),
            "prefill_seconds": pp,
            "decode_seconds": dt,
            "prefill_tokens_per_s": sum(x.get("prompt_n", 0) for x in tt) / pp
            if pp
            else None,
            "decode_tokens_per_s": sum(x.get("predicted_n", 0) for x in tt) / dt
            if dt
            else None,
            "prompt_lengths": distribution([r["input_tokens_counted"] for r in items]),
            "stop_reasons": dict(
                Counter(
                    r.get("finish") or r.get("status", "outstanding") for r in items
                )
            ),
        }
    op_times = {}
    intervals = {"search": [], "read_document": []}
    for f in sorted((WORK / "checkpoints").glob("*.time.json")):
        item = read(f)
        op = read(WORK / "receipts" / (item["id"] + ".json"))
        name = op["request"]["name"]
        intervals.setdefault(name, []).append((item["start_utc"], item["end_utc"]))
        op_times.setdefault(name, []).append(op["seconds"])
    metrics, servers = projection_metrics()
    models = [(r["start_utc"], r.get("end_utc")) for r in calls if "start_utc" in r]
    search = intervals.get("search", [])
    actors = [
        (r["start_utc"], r.get("end_utc")) for r in calls if r["phase"] == "validation"
    ]
    formal_search = [
        t
        for k, t in (
            (f.name, read(f)) for f in (WORK / "checkpoints").glob("qwen-V*.time.json")
        )
        if t.get("start_utc")
        and read(WORK / "receipts" / (t["id"] + ".json"))["request"]["name"] == "search"
    ]
    si = [(x["start_utc"], x["end_utc"]) for x in formal_search]
    return {
        "roles": out,
        "service_loads": servers,
        "phase_wall_and_machine_peaks": metrics,
        "model_request_wall_union_s": interval_union(models),
        "model_request_accumulated_s": sum(r.get("seconds", 0) for r in calls),
        "model_queue_seconds": sum(r.get("queue_s", 0) for r in calls),
        "completed_tool_seconds": {
            k: {
                "sum": sum(v),
                "distribution": distribution(v),
                "timed_wall_union_s": interval_union(intervals[k]),
                "missing_timestamps": sum(
                    a is None or b is None for a, b in intervals[k]
                ),
            }
            for k, v in op_times.items()
        },
        "timed_model_and_search_union_s": interval_union(models + search),
        "validation_inference_and_retrieval_service_overlap_s": max(
            0,
            round(
                interval_union(actors)
                + interval_union(si)
                - interval_union(actors + si),
                3,
            ),
        ),
        "validation_retrieval_queue": "Per-operation duration starts after admission to the common accelerator gate. Model and search intervals describe service work, not separate CUDA kernel counters.",
        "electricity_kwh": None,
    }


def preflight():
    s = WORK / "system"

    def globbed(pat):
        return [read(x) for x in sorted(s.glob(pat))]

    raw = optional(s / "context-probe-stable32.json")
    projection = None
    if raw:
        log = raw["policy_check"]
        projection = {k: v for k, v in raw.items() if k != "policy_check"}
        projection.update({k: v for k, v in log.items() if k != "changes"})
        projection["affected_messages"] = len(log["changes"])
    retr = [
        *globbed("retrieval-original-*.json"),
        *globbed("retrieval-cpu-*.json"),
        *globbed("retrieval-host-weights-*.json"),
    ]
    return {
        "machine": read(s / "hardware-initial.json"),
        "selection": optional(s / "selected-profile.json"),
        "downloaded_artifacts": read(s / "installation.json"),
        "retained_retrieval_data": read(s / "retrieval-sources.json"),
        "retrieval_candidate_calibrations": retr,
        "hard_boundary_retrievals": optional(s / "retrieval-boundaries-stable32.json"),
        "cpu_only_generator": optional(s / "cpu-answer.json"),
        "measured_placements": globbed("placement-*.json"),
        "possible_context_expansion": optional(s / "expansion-headroom.json"),
        "original_pages": optional(s / "pages.json"),
        "native_tools_and_schemas": optional(s / "fixture-stable32.json"),
        "longest_probed_window": optional(s / "window-stable32.json"),
        "archived_history_projection": projection,
        "scheduling_controls": [
            optional(s / f"schedule-stable32-{n}.json") for n in (1, 2)
        ],
        "synthetic_upstream_actor": optional(s / "actor-wiring-stable32.json"),
    }


def learning():
    from fd9_qwen_common import HISTORY, digest

    imp = read(P / "source_import.lock.json")
    rows = []
    for v in imp["reviews"]:
        if v["id"].startswith("reflect-"):
            s = read(HISTORY / "learning" / (v["id"] + ".json"))
            rows.append(
                {
                    **v,
                    "kind": "reflection",
                    "stage": s["raw"].get("stage"),
                    "outcome": s["raw"]["status"],
                    "eligible": s["admit"],
                    "quote_refs": s["verified_witnesses"],
                }
            )
    local = optional(WORK / "learning/qwen-reflect-S21-r1.json")
    if local:
        rows.append(
            {
                "id": local["id"],
                "kind": "reflection",
                "authorship": "local_Qwen3",
                "outcome": local["raw"].get("status"),
                "stage": local["raw"].get("stage"),
                "eligible": local["admit"],
                "instance_risk": local["instance_risk"],
                "quote_refs": local["verified_witnesses"],
                "input_sha256": local["input_sha256"],
                "raw_output_sha256": digest(local["raw"]),
                "coverage": local["coverage"],
            }
        )
    for f in sorted((WORK / "checkpoints").glob("curate-*.json")):
        v = read(f)
        rows.append(
            {
                "kind": "curation",
                "authorship": "local_Qwen3",
                **{
                    k: v[k]
                    for k in (
                        "id",
                        "step",
                        "before_sha256",
                        "after_sha256",
                        "reflection_ids",
                        "provenance",
                        "decisions",
                        "input_sha256",
                        "response_sha256",
                    )
                },
            }
        )
    # Historical verified witnesses have hashes and offsets only; explicitly select public keys.
    for row in rows:
        if "quote_refs" in row:
            row["quote_refs"] = [
                {
                    k: v
                    for k, v in w.items()
                    if k
                    in (
                        "side",
                        "event",
                        "doc_sha256",
                        "quote_sha256",
                        "chars",
                        "char_range",
                    )
                }
                for w in row["quote_refs"]
            ]
    return rows


def cases():
    out = []
    for f in sorted((WORK / "reviewer").glob("V*.json")):
        v = read(f)
        # Only independently joined operation IDs and frozen rule IDs are released from free-text model review.
        out.append(
            {
                "case": v["case"],
                "left": v["left"],
                "right": v["right"],
                "outcome": v["outcome"],
                "branches": v["concrete"],
                "model_review_sha256": hashfile(f),
                "verified_refs": [
                    {k: d[k] for k in ("events", "frozen_rule_ids")}
                    for d in v["local_model_evidence"]
                ],
                "review_fault": v["fault"],
            }
        )
    return out


def dump_json(path, v):
    from experiment_runtime.scheduler import publish_bytes

    publish_bytes(path, (json.dumps(v, ensure_ascii=False, indent=2) + "\n").encode())


def write_lines(path, items):
    from experiment_runtime.scheduler import publish_bytes

    publish_bytes(
        path,
        "".join(
            json.dumps(x, ensure_ascii=False, separators=(",", ":")) + "\n"
            for x in items
        ).encode(),
    )


def report():
    from fd9_qwen_analysis import all_rows, pairing
    from fd9_qwen_common import digest
    from fd9_qwen_report_zh import narrative, case_text
    from experiment_runtime.scheduler import publish_bytes

    slots = all_rows()
    comp, pairs = pairing(slots)
    calls = public_calls()
    archive = read(WORK / "system/archive-verification.json")
    guard = read(WORK / "system/router-guards-v1.json")
    ready = (WORK / "reviewer/analysis-seal.json").is_file() and all(
        z["graded"] for z in slots
    )
    snapshot = digest(
        [
            [(v["id"], v.get("status"), v.get("response_sha256")) for v in calls],
            [(v["run"], v.get("run_sha256"), v.get("grade_sha256")) for v in slots],
        ]
    )[:16]
    hw = preflight()
    rt = runtime(calls)
    lr = learning()
    cq = cases()
    original = read(ROOT / "reports/fd9/checkpoints/source90/milestone.json")
    cost = {
        "historical_DeepSeek": {
            "closed_requests": original["paid_records"],
            "prior_usd": 3.35603517,
            "prior_tokens": 90539998,
            "source_runs": original["source_runs"],
            "validation_first_attempts": original["validation_first_attempts"],
        },
        "local": {
            "unique_requests": len(calls),
            "received": sum(r.get("status") == "received" for r in calls),
            "prompt_tokens": sum(v["prompt_tokens"] for v in rt["roles"].values()),
            "generated_tokens": sum(
                v["generated_tokens"] for v in rt["roles"].values()
            ),
            "attempts": sum(len(v["attempts"]) for v in calls),
            "new_remote_model_requests": sum(v["remote_requests"] for v in calls),
            "new_remote_api_cost_usd": sum(v["remote_api_cost"] for v in calls),
            "new_cloud_purchases": 0,
            "electricity_cost": None,
        },
    }
    checks = {
        "study_complete": ready,
        "old_manifests_at_their_release": archive,
        "old_fd9_checkpoint_manifest_sha256": hashfile(
            ROOT / "reports/fd9/checkpoints/source90/manifest.json"
        ),
        "old_fd9_checkpoint_files": len(
            read(ROOT / "reports/fd9/checkpoints/source90/manifest.json")["files"]
        ),
        "old_FD9_asset_freeze_absent": not (
            ROOT / "protocol/fd9/asset_freeze.json"
        ).exists(),
        "old_fd9_validation_first_attempts": original["validation_first_attempts"],
        "public_dispatch_replay": guard["guards"],
        "egress_denials": (optional(P / "plan.json") or {}).get(
            "negative_network_probes"
        ),
        "source_pairs": 7,
        "original_source_trajectories": 90,
        "source_reruns": 0,
        "calibration_of_old_labels": optional(WORK / "system/grader-calibration.json"),
        "actor_inputs_released": len(list((WORK / "cases").glob("V*.input.json"))),
        "gold_released": len(list((WORK / "scoring").glob("V*.gold.json"))),
        "sealed_first_answers": sum(z["sealed"] for z in slots),
        "graded": sum(z["graded"] for z in slots),
        "analysis_seal": optional(WORK / "reviewer/analysis-seal.json"),
        "local_request_receipt_hashes_checked": sum(
            bool(v.get("response_sha256")) for v in calls
        ),
        "local_attempts_with_recovery": len(
            [v for v in calls if len(v["attempts"]) > 1]
        ),
        "active_or_unconfirmed": [
            v["id"] for v in calls if not v.get("response_sha256")
        ],
        "wiring_and_tool_recovery": hw["synthetic_upstream_actor"],
    }
    snapshot = digest([snapshot, hw, rt, lr, cq, checks, cost])[:16]
    dest = R if ready else R / "checkpoints" / snapshot
    for name, data in [
        ("hardware_preflight", hw),
        ("runtime_metrics", rt),
        ("cost_summary", cost),
        ("comparison_summary", comp),
        ("engineering_checks", checks),
    ]:
        dump_json(dest / (name + ".json"), data)
    for name, data in [
        ("calls.redacted", calls),
        ("learning_receipts.redacted", lr),
        ("new_task_results", slots),
        (
            "validation_slots",
            [
                {
                    k: v[k]
                    for k in (
                        "case",
                        "arm",
                        "run",
                        "started",
                        "sealed",
                        "graded",
                        "status",
                    )
                }
                for v in slots
            ],
        ),
        ("paired_results", pairs),
        ("review_cases.redacted", cq),
    ]:
        write_lines(dest / (name + ".jsonl"), data)
    publish_bytes(
        dest / "summary.md", narrative(slots, comp, hw, rt, cost, checks, lr).encode()
    )
    publish_bytes(dest / "qualitative_cases.md", case_text(cq, slots).encode())
    if not ready:
        checkpoint_manifest(dest)
    print(
        "Redacted publication",
        rel(dest),
        "sealed",
        checks["sealed_first_answers"],
        "graded",
        checks["graded"],
    )
    return dest


def checkpoint_manifest(dest):
    assert dest.parent == R / "checkpoints"
    inputs = [p for p in dest.iterdir() if p.is_file() and p.name != "manifest.json"]
    plan = P / "plan.json"
    if plan.is_file():
        inputs.extend(
            [
                plan,
                P / "model.lock.json",
                P / "context_policy.json",
                P / "source_import.lock.json",
            ]
        )
        inputs.extend(ROOT / "scripts" / n for n in read(plan)["frozen_code"])
    dump_json(
        dest / "manifest.json",
        {
            "stage": "local_migration_progress",
            "complete": False,
            "files": {rel(p): hashfile(p) for p in sorted(inputs)},
        },
    )
    verify_checkpoint(dest.name)


def verify_checkpoint(name):
    from fd9_checkpoint import verify as original

    assert re.fullmatch("[a-f0-9]{16}", name)
    original()
    d = R / "checkpoints" / name
    m = read(d / "manifest.json")
    assert not m["complete"] and all(
        hashfile(ROOT / k) == h for k, h in m["files"].items()
    )
    slots = lines(d / "validation_slots.jsonl")
    assert len(slots) == len({(v["case"], v["arm"]) for v in slots}) == 96
    c = read(d / "cost_summary.json")["local"]
    assert c["new_remote_model_requests"] == c["new_remote_api_cost_usd"] == 0
    assert len(lines(d / "calls.redacted.jsonl")) == c["unique_requests"]
    print(
        "Verified local migration checkpoint",
        name,
        "sealed",
        sum(v["sealed"] for v in slots),
        "/ 96",
    )


def public_files():
    paths = [
        ROOT / GU,
        *ROOT.glob("scripts/fd9_qwen*.py"),
        *ROOT.glob("tests/test_fd9_qwen*.py"),
        *P.glob("*.json"),
        *A.glob("*.md"),
        *R.glob("*.json"),
        *R.glob("*.md"),
        *R.glob("*.jsonl"),
    ]
    return sorted(set(p for p in paths if p.is_file() and p != R / "manifest.json"))


def seal():
    assert report() == R, "A checkpoint with pending slots cannot seal the study"
    from fd9_checkpoint import verify as old_verify
    from fd9_qwen_common import verified_freeze
    from fd9_qwen_protocol import check

    old_verify()
    check()
    verified_freeze()
    assert (R / "README.md").is_file()
    check_raw_scope()
    dump_json(
        R / "manifest.json",
        {
            "study": "FD9-Qwen",
            "study_complete": True,
            "files": {rel(f): hashfile(f) for f in public_files()},
        },
    )
    verify()


def check_raw_scope():
    from fd9_qwen_common import ARMS, filehash, slots
    from fd9_qwen_model import records

    manifest = read(WORK / "system/first-answers-sealed.json")
    assert set(manifest["runs"]) == {f"qwen-{z['case']}-{z['arm']}" for z in slots()}
    assert all(
        filehash(WORK / "runs" / (i + ".json")) == h
        for i, h in manifest["runs"].items()
    )
    for s in slots():
        i = f"qwen-{s['case']}-{s['arm']}"
        r = read(WORK / "runs" / (i + ".json"))
        assert r["turns"] <= 50 and r["operations"] <= 50
        assert r["case"] == s["case"] and r["arm"] == s["arm"] in ARMS
        for op in r["ops"]:
            v = read(WORK / "receipts" / (op["id"] + ".json"))
            assert (
                op["run"] == i
                and hashlib.sha256(v["text"].encode()).hexdigest()
                == op["visible_sha256"]
            )
    assert all(v.get("status") for v in records())


def verify():
    # This entry point works in a fresh checkout with plain Python and no private artifacts.
    from fd9_checkpoint import verify as historical_verify

    historical_verify()
    m = read(R / "manifest.json")
    assert m["study_complete"] and all(
        hashfile(ROOT / k) == v for k, v in m["files"].items()
    )
    orig = read(ROOT / "protocol/fd9/sample_manifest.redacted.json")["cases"]
    expected = [
        (z["case"], "L-T" if a == "L" else a)
        for z in orig
        if z["split"] == "validation"
        for a in z["order"]
    ]
    rows = lines(R / "new_task_results.jsonl")
    slots = lines(R / "validation_slots.jsonl")
    assert [(z["case"], z["arm"]) for z in rows] == [
        (z["case"], z["arm"]) for z in slots
    ] == expected and len(set(expected)) == 96
    assert all(z["started"] and z["sealed"] and z["graded"] for z in rows)
    calls = lines(R / "calls.redacted.jsonl")
    cost = read(R / "cost_summary.json")["local"]
    assert len(calls) == len({c["id"] for c in calls}) == cost["unique_requests"]
    assert all(
        c["backend"] == "local_llama_cpp"
        and c["model"] == "qwen3-8b-local"
        and c["remote_requests"] == c["remote_api_cost"] == 0
        for c in calls
    )
    assert cost["new_remote_model_requests"] == cost["new_remote_api_cost_usd"] == 0
    for field, usage in (
        ("prompt_tokens", "prompt_tokens"),
        ("generated_tokens", "completion_tokens"),
    ):
        assert cost[field] == sum(c.get("usage", {}).get(usage, 0) for c in calls)
    freeze = read(P / "asset_freeze.json")
    plan = read(P / "plan.json")
    assert (
        hashfile(A / "L-T.md") == freeze["learned_sha256"]
        and hashfile(P / "plan.json") == freeze["plan_sha256"]
    )
    for name, h in plan["frozen_code"].items():
        assert hashfile(ROOT / "scripts" / name) == h
    comp = read(R / "comparison_summary.json")
    for arm, c in comp["groups"].items():
        bunch = [z for z in rows if z["arm"] == arm]
        assert c["correct"] == sum(z["correct"] is True for z in bunch)
        assert c["wrong"] == sum(z["correct"] is False for z in bunch)
        assert (
            c["unknown_among_graded"] == sum(z["correct"] is None for z in bunch)
            and c["planned"] == 24
        )
    assert len(lines(R / "paired_results.jsonl")) == 120
    assert (
        read(R / "engineering_checks.json")["old_FD9_asset_freeze_absent"]
        and not (ROOT / "protocol/fd9/asset_freeze.json").exists()
    )
    print(
        "Verified FD9-Qwen public release",
        len(m["files"]),
        "files,",
        len(rows),
        "slots,",
        len(calls),
        "local requests",
    )
    return True


if __name__ == "__main__":
    if sys.argv[1:] == ["verify"]:
        verify()
    elif len(sys.argv) == 3 and sys.argv[1] == "verify-checkpoint":
        verify_checkpoint(sys.argv[2])
    else:
        raise SystemExit(
            "Use fd9_qwen.py for local research commands, or fd9_qwen_release.py verify for the public release."
        )
