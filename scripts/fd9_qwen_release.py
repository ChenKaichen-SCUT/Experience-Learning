"""Redacted FD9-Qwen publications and dependency-free release verification."""

import json
import hashlib
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime
from itertools import groupby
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
    for path in sorted(system.glob("telemetry-*.jsonl")):
        if path.with_suffix(".json").is_file():
            continue
        # A checkpoint handoff or an interruption can precede the monitor's final write.
        # Keep the observed interval separate from complete phase wall times.
        first = last = None
        peaks = {}
        count = 0
        with path.open("rb") as samples:
            for line in samples:
                if not line.endswith(b"\n"):
                    break
                sample = json.loads(line)
                first = first or sample["utc"]
                last = sample["utc"]
                for key in (
                    "ram_available", "commit_available", "vram_mib", "swap_used",
                    "child_working_set_sum", "gpu_percent",
                ):
                    agg = min if key in ("ram_available", "commit_available") else max
                    peaks[key] = agg(sample[key], peaks.get(key, sample[key]))
                count += 1
        if count:
            phase = path.stem.removeprefix("telemetry-").rsplit("-", 1)[0]
            measurements.append({
                "phase": phase,
                "status": "samples_only",
                "wall_s": None,
                "first_observation_utc": first,
                "last_observation_utc": last,
                "observed_wall_lower_bound_s": utc_seconds(last) - utc_seconds(first),
                "samples": count,
                "missed_samples": None,
                **peaks,
            })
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
                "source-history-coverage-",
                "source-closing-",
                "curate-",
                "freeze-assets-",
                "grade-calibration-",
                "grade-unsupported-calibration-",
                "evaluate-",
                "grade-new-",
                "analyze-",
                "three-case-scoring-and-review-",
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
    from fd9_qwen_common import digest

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
        if not v.get("identity") and v["phase"] == "preflight":
            match = re.fullmatch(r"qwen-probe-(.+)-[12]", i)
            launch = (
                "diagnostic-cpu"
                if i == "qwen-engineering-cpu-arithmetic"
                else "profile-" + match[1]
                if match
                else None
            )
            if launch:
                files = [
                    (p, read(p)) for p in (WORK / "system").glob(launch + "-*.json")
                ]
                candidates = [
                    (p, s)
                    for p, s in files
                    if digest(s["config"]) == v["config_sha256"]
                    and s["model_alias"] == v["model"]
                ]
                template = {s["template_sha256"] for p, s in candidates}
                assert candidates and len(template) == 1
                ins = read(WORK / "system/installation.json")
                v["deployment_identity_from_launch_receipt"] = {
                    "weights_sha256": ins["artifacts"][0]["sha256"],
                    "build": ins["commit"],
                    "template_sha256": template.pop(),
                    "launches": [
                        {"receipt": p.stem, "sha256": hashfile(p)}
                        for p, _ in candidates
                    ],
                }
        # Only receipt metadata, timestamps and aggregate timings leave the local machine.
    return rows


def projection_records(slots, calls):
    sent = {v["id"]: v for v in calls}
    all_logs = []
    for row in slots:
        name = row["run"]
        refs = []
        for p in sorted((WORK / "checkpoints").glob(name + "-*.context.json")):
            ident = p.name.removesuffix(".context.json")
            assert re.fullmatch(re.escape(name) + r"-(d\d{2}|close)", ident)
            entry = read(p)
            response = sent.get(ident, {})
            ref = {
                "id": ident,
                "case": row["case"],
                "arm": row["arm"],
                "sent": ident in sent,
                "response_status": response.get("status"),
                "finish": response.get("finish"),
                "original_tokens": entry["original_tokens"],
                "actual_tokens": entry["actual_tokens"],
                "applied": entry["applied"],
                "source_message_digests": [
                    x["before_sha256"] for x in entry["changes"]
                ],
                "context_receipt_sha256": hashfile(p),
            }
            refs.append(ref)
        # A terminal closure follows all numbered ordinary decisions.
        refs.sort(key=lambda r: (r["id"].endswith("-close"), r["id"]))
        row["all_context_attempts"] = len(refs)
        row["projected_actual_requests"] = sum(r["sent"] and r["applied"] for r in refs)
        row["projected_inputs_that_could_not_be_sent"] = sum(
            not r["sent"] and r["applied"] for r in refs
        )
        row["first_projected_actual_request"] = next(
            (r["id"] for r in refs if r["sent"] and r["applied"]), None
        )
        all_logs.extend(refs)
    return all_logs


def public_operations(slots):
    from fd9_qwen_common import digest

    out = []
    for row in slots:
        if not row["sealed"]:
            continue
        run = read(WORK / "runs" / (row["run"] + ".json"))
        for op in run["ops"]:
            raw = read(WORK / "receipts" / (op["id"] + ".json"))
            q = raw["request"]
            args = q["args"]
            assert digest(raw) == op["receipt_sha256"]
            entry = {
                k: op[k]
                for k in (
                    "id",
                    "run",
                    "case",
                    "arm",
                    "turn",
                    "step",
                    "name",
                    "ok",
                    "seconds",
                    "args_sha256",
                    "call_sha256",
                    "receipt_sha256",
                    "visible_sha256",
                )
            }
            entry["visible_before_batch_sha256"] = q["seen_sha256"]
            if entry["name"] not in ("search", "read_document"):
                entry["unregistered_name_sha256"] = digest(entry["name"])
                entry["name"] = "unregistered_tool"
            if op["name"] == "search":
                entry["ranks"] = [
                    {
                        "rank": j,
                        "document_sha256": digest(str(d["docid"])),
                        "window_sha256": hashlib.sha256(
                            d["snippet"].encode()
                        ).hexdigest(),
                    }
                    for j, d in enumerate(raw.get("docs", []), 1)
                ]
            elif op["name"] == "read_document":
                entry["document_sha256"] = digest(str(args.get("docid", "")))
                page = args.get("page", 0)
                entry["page"] = page if type(page) is int else None
                entry["source_ranges"] = [x["chars"] for x in raw.get("ranges", [])]
            out.append(entry)
    return out


def runtime(calls):
    roles = defaultdict(list)
    phases = defaultdict(list)
    for v in calls:
        roles[v["role"]].append(v)
        phase = v["phase"]
        if v["id"].startswith("qwen-cal-"):
            phase = (
                "historical_calibration_supplement"
                if v["id"].startswith(("qwen-cal-S28-r1-", "qwen-cal-S28-r3-"))
                else "historical_calibration_core"
            )
        phases[phase].append(v)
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
        if name not in ("search", "read_document"):
            name = "unregistered_tool"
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
    # The model response and first tool start bound ordinary dispatch overhead.
    # For later calls in one batch the preceding tool end is the matching bound.
    by_id = {r["id"]: r for r in calls}
    gaps = defaultdict(list)
    for p in sorted((WORK / "runs").glob("qwen-V*.json")):
        rr = read(p)
        previous = {}
        for op in rr["ops"]:
            timing = optional(WORK / "checkpoints" / (op["id"] + ".time.json"))
            if not timing or not timing["start_utc"]:
                continue
            turn = op["turn"]
            end = previous.get(turn) or by_id.get(rr["run"] + f"-d{turn:02d}", {}).get(
                "end_utc"
            )
            if end:
                sec = utc_seconds(timing["start_utc"]) - utc_seconds(end)
                if sec >= 0:
                    name = (
                        op["name"]
                        if op["name"] in ("search", "read_document")
                        else "unregistered_tool"
                    )
                    gaps[name].append(sec)
            previous[turn] = timing["end_utc"]
    def closed_span(items):
        closed = [v for v in items if v.get("start_utc") and v.get("end_utc")]
        if not closed:
            return None
        first = min(closed, key=lambda v: utc_seconds(v["start_utc"]))["start_utc"]
        last = max(closed, key=lambda v: utc_seconds(v["end_utc"]))["end_utc"]
        return {
            "start_utc": first,
            "end_utc": last,
            "wall_s": round(utc_seconds(last) - utc_seconds(first), 4),
            "model_service_wall_union_s": interval_union(
                (v["start_utc"], v["end_utc"]) for v in closed
            ),
            "closed_requests": len(closed),
        }

    formal = [v for v in calls if v["phase"] in ("learning", "validation", "grading", "analysis")
              or v["id"].startswith("qwen-cal-")]
    return {
        "roles": out,
        "first_to_latest_completed_formal_request": closed_span(formal),
        "first_to_latest_completed_validation_actor_request": closed_span(
            v for v in calls if v["phase"] == "validation"
        ),
        "request_totals_by_phase": {
            k: {
                "requests": len(items),
                "prompt_tokens": sum(
                    v.get("usage", {}).get("prompt_tokens", 0) for v in items
                ),
                "generated_tokens": sum(
                    v.get("usage", {}).get("completion_tokens", 0) for v in items
                ),
                "services_wall_union_s": interval_union(
                    [(v["start_utc"], v.get("end_utc")) for v in items]
                ),
                "accumulated_response_seconds": sum(v.get("seconds", 0) for v in items),
            }
            for k, items in phases.items()
        },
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
        "validation_decision_or_previous_tool_to_tool_start_s": {
            k: {"sum": sum(v), "distribution": distribution(v)} for k, v in gaps.items()
        },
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


def source_witness_mapping(review):
    raw = review.get("raw")
    if not raw:
        return None
    events = {}
    visible = {}
    for f in sorted((WORK / "http").glob("qwen-reflect-S21-r1-block??.request.json")):
        packet = json.loads(read(f)["messages"][1]["content"])
        for batch in packet["batches"]:
            side = batch["side"]
            for event in batch["events"]:
                events[event["id"]] = side
                for o in event.get("observations", []):
                    text = o["text"] if "text" in o else visible[o["same_text_as"]][1]
                    visible[o["key"]] = (side, text)

    counts = Counter()
    found_by_side = Counter()
    for item in raw["evidence"]:
        cited, quote = item["event"], item["exact_quote"]
        counts["proposed"] += 1
        counts["side_used_as_event"] += cited in ("correct", "incorrect")
        candidate_keys = raw["source_event_ids"].get(cited, [])
        at_listed = any(
            origin == cited and quote in text
            and any(k == ref or k.startswith(ref + "-r") for ref in candidate_keys)
            for k, (origin, text) in visible.items()
        )
        counts["found_verbatim_anywhere_in_pair"] += any(quote in text for _, text in visible.values())
        if at_listed:
            found_by_side[cited] += 1
    return {
        "counts": dict(counts),
        "separately_listed_event_ids": {
            side: {"proposed": len(ids), "valid_on_side": sum(events.get(key) == side for key in ids)}
            for side, ids in raw["source_event_ids"].items()
        },
        "found_verbatim_in_separately_listed_same_side_events": dict(found_by_side),
        "posthoc_lookup_used_for_admission": False,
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
                    "input_sha256": s["input_sha256"],
                    "wire_request_sha256": hashfile(
                        HISTORY / "http" / (v["id"] + ".request.json")
                    ),
                    "wire_response_sha256": hashfile(
                        HISTORY / "http" / (v["id"] + ".response.json")
                    ),
                    "eligible": s["admit"],
                    "quote_refs": s["verified_witnesses"],
                }
            )
    local = optional(WORK / "learning/qwen-reflect-S21-r1.json")
    if local:
        block_proofs = []
        directory = WORK / "checkpoints"
        verified_blocks = sorted([
            *directory.glob(local["id"] + "-block*-verified.json"),
            *directory.glob(local["id"] + "-block*-coverage-only.json"),
        ])
        for f in verified_blocks:
            check = read(f)
            ident = f.name.removesuffix("-verified.json").removesuffix("-coverage-only.json")
            request = read(WORK / "http" / (ident + ".request.json"))
            packet = json.loads(request["messages"][1]["content"])
            observed = {
                o["key"]: o.get("text")
                for batch in packet["batches"]
                for event in batch["events"]
                for o in event.get("observations", [])
            }
            counts = Counter()
            refs = []
            for accepted, items in (
                (True, check["accepted"]),
                (False, check["rejected"]),
            ):
                for w in items:
                    k = w["key"]
                    q = w["quote"]
                    if k not in observed:
                        reason = "key_outside_block"
                    elif observed[k] is None:
                        reason = "only_duplicate_reference_visible"
                    elif len(q.strip()) < 4:
                        reason = "too_short"
                    elif q not in observed[k]:
                        reason = "not_verbatim_at_key"
                    else:
                        reason = "verified"
                    assert (reason == "verified") == accepted
                    counts[reason] += 1
                    refs.append(
                        {
                            "proposed_key_utf8_sha256": hashlib.sha256(
                                k.encode()
                            ).hexdigest(),
                            "quote_utf8_sha256": hashlib.sha256(q.encode()).hexdigest(),
                            "role": w["role"],
                            "decision": reason,
                        }
                    )
            block_proofs.append(
                {
                    "id": ident,
                    "events": sum(len(batch["events"]) for batch in packet["batches"]),
                    "scope": "coverage_only" if f.name.endswith("-coverage-only.json") else "primary",
                    "decisions": dict(counts),
                    "witnesses": refs,
                }
            )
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
                "block_quote_checks": block_proofs,
            }
        )
        incomplete = []
        for path in sorted((WORK / "http").glob(local["id"] + "-block*.response.json")):
            raw = read(path)
            choices = raw.get("choices", [])
            if not choices or choices[0].get("finish_reason") != "length":
                continue
            text = choices[0]["message"].get("content") or ""
            try:
                json.loads(text)
                offset = None
            except json.JSONDecodeError as exc:
                offset = exc.pos
            incomplete.append({
                "id": path.name.removesuffix(".response.json"),
                "ordinary_chars": len(text),
                "finish_reason": "length",
                "parse_error_char_offset": offset,
                "private_response_sha256": hashfile(path),
            })
        rows[-1]["length_terminated_blocks"] = incomplete
        rows[-1]["coverage_followthrough"] = optional(WORK / "system/source-history-coverage.json")
        for field, filename in (
            ("closing_source_review", "S21-coverage-closing.json"),
            ("lossless_source_review", "S21-lossless-closing.json"),
        ):
            closing_review = optional(WORK / "learning" / filename)
            if not closing_review:
                continue
            rows[-1][field] = {
                k: closing_review[k] for k in (
                    "id", "primary_reflection_sha256", "source_coverage_sha256",
                    "closing_input_sha256", "input_tokens", "slot_tokens",
                    "minimum_output_space", "quotes_presented", "eligible", "submitted",
                    "wire_request_sha256", "ordinary_response_sha256", "model_status",
                    "quoted_in_visible_block_record", "technical", "candidate_text_risks",
                    "lossless_index",
                ) if k in closing_review
            }
            rows[-1][field]["witness_sides"] = dict(Counter(
                w["side"] for w in closing_review["verified_witnesses"]
            ))
            rows[-1][field]["source_reference_crosscheck"] = source_witness_mapping(closing_review)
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
        allowed_sources = set(v["reflection_ids"])
        safe_reasons = {
            "validated_by_upstream_ledger", "invalid_provenance", "invalid_content",
            "invalid stage", "instance_identifier", "source_answer", "verbatim_question",
            "exact_query", "document_id",
        }
        for d in rows[-1]["decisions"]:
            source_ids = d["sources"]
            d["sources"] = [i for i in source_ids if i in allowed_sources]
            d["unknown_source_string_digests"] = [digest(i) for i in source_ids if i not in allowed_sources]
            if d["reason"] not in safe_reasons:
                d["original_reason_sha256"] = digest(d["reason"])
                d["reason"] = "upstream_ledger_rejection"
    # Historical verified witnesses have hashes and offsets only; explicitly select public keys.
    for row in rows:
        if row["authorship"] == "local_Qwen3":
            row["wire_receipts"] = [
                {
                    "id": f.name.removesuffix(".request.json"),
                    "request_sha256": hashfile(f),
                    "response_sha256": hashfile(resp)
                    if (
                        resp := f.with_name(
                            f.name.replace(".request.json", ".response.json")
                        )
                    ).is_file()
                    else None,
                }
                for f in sorted((WORK / "http").glob(row["id"] + "*.request.json"))
            ]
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


def historical_judges():
    from fd2_upstream import evaluation
    from fd5_score import norm
    from fd9_qwen_common import HISTORY, digest
    from fd9_qwen_score import CALIBRATION

    judge = evaluation("judge")
    out = []
    for f in sorted((WORK / "scoring").glob("qwen-cal-S*.verified.json")):
        case = f.name.removeprefix("qwen-cal-").removesuffix(".verified.json")
        old = read(HISTORY / "scoring" / (case + ".verified.json"))
        local = read(f)
        item = {"source": case, "cohort": "original_eight" if case in CALIBRATION else "supplement",
                "historical_method": old["method"], "local_method": local["method"],
                "historical_correct": old["correct"], "local_correct": local["correct"]}
        a, b = HISTORY / "http" / ("grade-" + case), WORK / "http" / ("qwen-cal-" + case + "-judge")
        reqs = [x.with_suffix(".request.json") for x in (a, b)]
        responses = [x.with_suffix(".response.json") for x in (a, b)]
        if all(x.is_file() for x in [*reqs, *responses]):
            prompts = [read(x)["messages"] for x in reqs]
            item["identical_official_messages"] = prompts[0] == prompts[1]
            item["prompt_message_hashes"] = [digest(v) for v in prompts]
            choices = [read(x).get("choices", []) for x in responses]
            if all(x and x[0].get("message") for x in choices):
                parsed = [judge.parse_judge_response(x[0]["message"].get("content") or "") for x in choices]
                extracted = [norm(v.get("extracted_final_answer") or "") for v in parsed]
                item["ordinary_parse_success"] = [not v["parse_error"] for v in parsed]
                item["finish_reasons"] = [x[0]["finish_reason"] for x in choices]
                item["identical_normalized_extraction"] = extracted[0] == extracted[1]
                item["raw_response_sha256s"] = [hashfile(path) for path in responses]
        out.append(item)
    return out


def grading_coverage():
    from fd9_qwen_common import HISTORY
    from fd9_qwen_score import observations

    coverage = []
    for f in sorted((WORK / "scoring").glob("qwen-*.verified.json")):
        alias = f.name.removesuffix(".verified.json")
        historical = alias.startswith("qwen-cal-S")
        if not historical and not alias.startswith("qwen-V"):
            continue
        root = HISTORY if historical else WORK
        run = alias.removeprefix("qwen-cal-") if historical else alias
        grade = read(f)
        obs = observations(read(root / "runs" / (run + ".json")), root)
        texts = {o["key"]: o["text"] for o in obs}
        submitted, usable = set(), set()
        for part in grade["chunks"]:
            usable.update(part["seen_keys"])
        whole = False
        quotes_in_synthesis = 0
        for req in sorted((WORK / "http").glob(alias + "-ev*.request.json")):
            suffix = req.name.removeprefix(alias + "-ev").removesuffix(".request.json")
            if not re.fullmatch(r"[0-9]*", suffix):
                continue
            body = json.loads(read(req)["messages"][1]["content"])
            if "scope" in body:
                for item in body["observations"]:
                    assert item["text"] in texts[item["key"]]
                    quotes_in_synthesis += 1
                continue
            for item in body["observations"]:
                assert item["text"] == texts[item["key"]]
                submitted.add(item["key"])
            if not suffix:
                whole = True
                if not grade.get("fault"):
                    usable.update(item["key"] for item in body["observations"])
        assert usable <= submitted <= texts.keys()
        proposed = {}
        for ending in ("-ev-format.response.json", "-ev.response.json"):
            output = optional(WORK / "http" / (alias + ending))
            choices = (output or {}).get("choices", [])
            if not choices or choices[0].get("finish_reason") != "stop":
                continue
            try:
                value = json.loads(choices[0]["message"].get("content") or "")
            except ValueError:
                continue
            if (isinstance(value, dict) and value.get("field") in ("supported", "unsupported", "uncertain")
                    and value.get("relations") in ("complete", "partial", "uncertain")):
                proposed = value
                break
        coverage.append({
            "id": alias,
            "scope": "old_calibration" if historical else "independent_validation",
            "unique_actor_observations": len(texts),
            "submitted_verbatim": len(submitted),
            "observations_in_usable_grading_blocks": len(usable),
            "unsubmitted_observations": len(texts) - len(submitted),
            "whole_observation_request": whole,
            "verified_excerpts_supplied_to_synthesis": quotes_in_synthesis,
            "grader_technical_fault": grade.get("fault"),
            "last_ordinary_field_verdict": proposed.get("field"),
            "last_ordinary_relations_verdict": proposed.get("relations"),
            "field_supported_to_uncertain_after_quote_check": (
                proposed.get("field") == "supported" and grade["field"] == "uncertain" and not grade.get("fault")
            ),
            "relations_complete_to_uncertain_after_quote_check": (
                proposed.get("relations") == "complete" and grade["relations"] == "uncertain" and not grade.get("fault")
            ),
            "rejected_witness_candidates_across_grading_steps": grade.get("discarded_quotes"),
            "verified_field_witnesses": sum(w["role"] == "field" for w in grade["witnesses"]),
            "verified_relation_witnesses": sum(w["role"] == "relation" for w in grade["witnesses"]),
            "field": grade["field"],
            "relations": grade["relations"],
        })
    return coverage


def other_branch_field_position(case, own_arm, other_arm, first):
    from fd9_qwen_common import digest
    from fd9_qwen_context import visible_parts
    from fd9_qwen_score import observations

    if not first:
        return None
    if not (WORK / "system/validation-grades.json").is_file():
        assert (WORK / "system/three-case-grades.json").is_file() and (P / "three_case_stop.json").is_file()
        stop = read(P / "three_case_stop.json")
        grades = read(WORK / "system/three-case-grades.json")["grades"]
        assert case in stop["selected_cases_in_original_order"]
        assert set(grades) == set(stop["included_attempts"]) and len(grades) == 12
        for arm in (own_arm, other_arm):
            name = f"qwen-{case}-{arm}"
            assert hashfile(WORK / "scoring" / (name + ".verified.json")) == grades[name]
    own = read(WORK / "scoring" / f"qwen-{case}-{own_arm}.verified.json")
    witness = next(w for w in own["witnesses"] if w["role"] == "field"
                   and w["event"] == first["event"] and w["quote_sha256"] == first["quote_sha256"]
                   and w["doc_sha256"] == first["doc_sha256"])
    quote = witness["quote"]
    run = read(WORK / "runs" / f"qwen-{case}-{other_arm}.json")
    seen = observations(run, WORK)
    same_doc = [o for o in seen if digest(o["doc"]) == first["doc_sha256"]]

    def position(rows):
        if not rows:
            return None
        return {k: rows[0][k] for k in ("event", "step", "turn", "rank", "page")}

    read_position = None
    for op in run["ops"]:
        if op["name"] != "read_document" or not op["ok"]:
            continue
        args = read(WORK / "receipts" / (op["id"] + ".json"))["request"]["args"]
        if digest(str(args["docid"])) == first["doc_sha256"]:
            read_position = {"event": op["id"], "step": op["step"], "turn": op["turn"],
                             "rank": None, "page": args.get("page", 0)}
            break
    visible = None
    if run["final"].strip() and run["decisions"]:
        final_id = run["decisions"][-1]["id"]
        msgs = read(WORK / "http" / (final_id + ".request.json"))["messages"]
        visible = False
        for msg in msgs:
            if msg["role"] != "tool":
                continue
            content = msg["content"]
            candidates = [(str(doc), text) for _, doc, _, text in visible_parts(content)]
            try:
                compressed = json.loads(content)
            except ValueError:
                compressed = None
            if isinstance(compressed, dict) and compressed.get("history_projection"):
                candidates.extend((str(v["docid"]), v["verbatim_prefix"]) for v in compressed["items"])
            if any(digest(doc) == first["doc_sha256"] and quote in text for doc, text in candidates):
                visible = True
                break
    return {
        "other_arm": other_arm,
        "first_search_returning_same_doc": position([o for o in same_doc if o["rank"] is not None]),
        "first_read_of_same_doc": read_position,
        "first_same_doc_observation_with_exact_quote": position([o for o in same_doc if quote in o["text"]]),
        "exact_quote_visible_in_other_final_from_same_doc": visible,
        "other_observed_exact_quote_in_any_doc": any(quote in o["text"] for o in seen),
    }


def cases():
    out = []
    for f in sorted((WORK / "reviewer").glob("V*.json")):
        v = read(f)
        for branch in v["concrete"]:
            other_arm = v["right"] if branch["arm"] == v["left"] else v["left"]
            branch["same_field_in_other_arm"] = other_branch_field_position(
                v["case"], branch["arm"], other_arm, branch["first_field"]
            )
            for action in branch.get("ordinary_operations", []):
                if action["tool"] not in ("search", "read_document"):
                    action["tool"] = "unregistered_tool"
                if type(action["read_page"]) is not int:
                    action["read_page"] = None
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
    projections = projection_records(slots, calls)
    operations = public_operations(slots)
    judge_coverage = grading_coverage()
    cases_by_arm = {(r["case"], r["arm"]): r for r in slots}
    supported_swings = []
    for pair in pairs:
        if pair["correct"] not in ("rescued", "regressed"):
            continue
        arm = pair["left"] if pair["correct"] == "rescued" else pair["right"]
        successful = cases_by_arm[pair["case"], arm]
        supported_swings.append(
            {
                "case": pair["case"],
                "left": pair["left"],
                "right": pair["right"],
                "direction": pair["correct"],
                "correct_arm": arm,
                "correct_arm_field": successful["field"],
                "correct_arm_relations": successful["relations"],
                "field_events": [
                    w["event"]
                    for w in successful.get("witnesses", [])
                    if w["role"] == "field"
                ],
            }
        )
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
    reviewed_rules = []
    for case in cq:
        if case["left"] != "L-T" or case["right"] != "K" or case["outcome"] != "rescued":
            continue
        left = cases_by_arm[case["case"], "L-T"]
        if left["field"] != "supported":
            continue
        branch = next(side for side in case["branches"] if side["arm"] == "L-T")
        own = {op["event"] for op in branch["ordinary_operations"]}
        links = [
            {"local_events": [e for e in ref["events"] if e in own],
             "frozen_rules": ref["frozen_rule_ids"]}
            for ref in case["verified_refs"] if ref["frozen_rule_ids"] and any(e in own for e in ref["events"])
        ]
        reviewed_rules.append({"case": case["case"], "links": links})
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
        "operating_system_network_observations": [
            read(path) for path in sorted((WORK / "system").glob("network-observation-*.json"))
        ],
        "source_pairs": 7,
        "original_source_trajectories": 90,
        "source_reruns": 0,
        "calibration_of_old_labels": optional(WORK / "system/grader-calibration.json"),
        "historical_judge_prompt_replay": historical_judges(),
        "unsupported_correct_calibration_supplement": optional(
            WORK / "system/grader-calibration-unsupported.json"
        ),
        "old_calibration_field_support_downgraded_after_quote_check": [
            r["id"] for r in judge_coverage if r["scope"] == "old_calibration"
            and r["field_supported_to_uncertain_after_quote_check"]
        ],
        "old_calibration_relations_downgraded_after_quote_check": [
            r["id"].removeprefix("qwen-cal-") for r in judge_coverage
            if r["scope"] == "old_calibration" and r["relations_complete_to_uncertain_after_quote_check"]
        ],
        "study_phase_handoff": optional(WORK / "system/calibration-phase-handoff.json"),
        "source_coverage_handoff": optional(WORK / "system/source-history-handoff.json"),
        "actor_inputs_released": len(list((WORK / "cases").glob("V*.input.json"))),
        "gold_released": len(list((WORK / "scoring").glob("V*.gold.json"))),
        "sealed_first_answers": sum(z["sealed"] for z in slots),
        "graded": sum(z["graded"] for z in slots),
        "validation_evidence_grading_coverage": {
            "checked": sum(r["scope"] == "independent_validation" for r in judge_coverage),
            "grades_with_unsubmitted_observations": sum(
                r["scope"] == "independent_validation" and r["unsubmitted_observations"] > 0
                for r in judge_coverage
            ),
            "grades_with_field_support_downgraded_after_quote_check": sum(
                r["scope"] == "independent_validation" and bool(r["field_supported_to_uncertain_after_quote_check"])
                for r in judge_coverage
            ),
            "grades_with_complete_relations_downgraded_after_quote_check": sum(
                r["scope"] == "independent_validation" and r["relations_complete_to_uncertain_after_quote_check"]
                for r in judge_coverage
            ),
            "grades_with_technical_evidence_fault": sum(
                r["scope"] == "independent_validation" and bool(r["grader_technical_fault"])
                for r in judge_coverage
            ),
        },
        "supported_primary_rescues_with_local_review_links": reviewed_rules,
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
        "local_regressions": optional(WORK / "system/local-regression-suite.json"),
    }
    if ready:
        import psutil

        checks["listeners_after_experiment"] = {
            str(p): sum(
                s.status == psutil.CONN_LISTEN and s.laddr.port == p
                for s in psutil.net_connections("tcp")
            )
            for p in (18081, 18082)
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
        # A short answer can be guessed against its bare hash. The full run receipt
        # already binds the answer to its private trajectory for authorized replay.
        ("new_task_results", [{k: v for k, v in row.items() if k != "final_answer_sha256"}
                              for row in slots]),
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
        ("supported_swings", supported_swings),
        ("context_attempts.redacted", projections),
        ("tool_calls.redacted", operations),
        ("review_cases.redacted", cq),
        ("grader_coverage.redacted", judge_coverage),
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
    learned = lines(d / "learning_receipts.redacted.jsonl")
    edits = [r for r in learned if r["kind"] == "curation"]
    eligible = sum(r["kind"] == "reflection" and r["eligible"] for r in learned)
    if edits and len(edits) == (eligible + 4) // 5 and (P / "asset_freeze.json").is_file():
        last = max(edits, key=lambda r: r["step"])
        freeze = read(P / "asset_freeze.json")
        assert hashfile(A / "L-T.md") == last["after_sha256"] == freeze["learned_sha256"]
        assert last["provenance"] == freeze["provenance"]
        assert hashfile(P / "plan.json") == freeze["plan_sha256"]
    print(
        "Verified local migration checkpoint",
        name,
        "sealed",
        sum(v["sealed"] for v in slots),
        "/ 96",
    )


def verify_deployment():
    """Authenticate installed bytes against the already published official sources without network."""
    from fd9_qwen_common import LOCAL, MANUAL, digest

    src = ROOT / "protocol/fd9/sources.lock.json"
    locked = read(src)
    observed = []
    for item in locked["resources"]:
        p = LOCAL / "fd2/data" / item["resource"]
        assert p.stat().st_size == item["bytes"] and hashfile(p) == item["sha256"], (
            item["resource"]
        )
        observed.append(item)
    prior = read(WORK / "system/retrieval-sources.json")
    assert prior["original_lock_sha256"] == hashfile(src)
    assert prior["resources_sha256"] == digest(observed)
    assert (
        prior["bytes"] == sum(z["bytes"] for z in observed)
        and hashfile(MANUAL) == locked["manual_sha256"]
    )
    model = read(P / "model.lock.json")["model"]
    gguf = LOCAL / "models/qwen3-8b"
    build = LOCAL / "tools/llama.cpp" / model["tag"]
    for x in model["artifacts"]:
        f = (gguf if x["name"].endswith(".gguf") else build) / x["name"]
        assert x["bytes"] == f.stat().st_size and x["sha256"] == hashfile(f), x["name"]
    for n, h in model["binaries"].items():
        assert hashfile(build / n) == h, n
    assert hashfile(gguf / "LICENSE") == model["license_sha256"]
    print(
        "Verified offline deployment",
        len(observed),
        "original retrieval artifacts,",
        len(model["binaries"]),
        "runtime binaries and the pinned GGUF",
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
    from fd9_qwen_common import historical, verified_freeze
    from fd9_qwen_protocol import check

    original = historical()
    verify_deployment()
    check()
    verified_freeze()
    assert (R / "README.md").is_file()
    isolation = check_raw_scope()
    isolation["original_source_runs_reverified_on_seal"] = len(original["sources"])
    isolation["original_reviews_reverified_on_seal"] = len(original["reviews"])
    isolation["original_paid_wires_reverified_on_seal"] = original["historical_bills"]
    isolation["original_source_import_lock_sha256"] = hashfile(P / "source_import.lock.json")
    isolation["installed_model_and_retrieval_files_reverified_on_seal"] = True
    dump_json(R / "branch_verification.json", isolation)
    privacy_check()
    dump_json(
        R / "manifest.json",
        {
            "study": "FD9-Qwen",
            "study_complete": True,
            "files": {rel(f): hashfile(f) for f in public_files()},
        },
    )
    verify()


def privacy_check(*, three_cases=False):
    """Check the public data and prose against private records after the applicable score seal."""
    from fd9_qwen_common import HISTORY

    destination = R
    directories = [R, A]
    if three_cases:
        from fd9_qwen_three import CASES, GRADES, SEAL, run_ids

        assert set(read(SEAL)["runs"]) == set(read(GRADES)["grades"]) == set(run_ids())
        assert {p.name for p in (WORK / "scoring").glob("V*.gold.json")} == {c + ".gold.json" for c in CASES}
        destination = R / "three_cases"
        directories.append(destination)
    else:
        assert read(WORK / "system/first-answers-sealed.json") and read(WORK / "system/validation-grades.json")
    blocked = {
        "reasoning_content",
        "exact_quote",
        "snippet",
        "quote",
        "question",
        "correct_answer",
        "api_key",
        "final_answer",
        "ordinary_final",
        "request_body",
        "response_body",
    }

    def strings(v):
        if isinstance(v, dict):
            clash = blocked & set(v)
            if clash:
                raise ValueError(
                    "Private field names in public output: " + str(sorted(clash))
                )
            for x in v.values():
                yield from strings(x)
        elif isinstance(v, list):
            for x in v:
                yield from strings(x)
        elif isinstance(v, str):
            yield v

    protected = {}
    for base in (HISTORY, WORK):
        for f in (base / "cases").glob("*.input.json"):
            q = read(f).get("question", "")
            if len(q.strip()) > 18:
                protected[q.casefold()] = "question"
        for f in (base / "scoring").glob("*.gold.json"):
            ans = read(f).get("target", "")
            if isinstance(ans, str) and len(ans.strip()) >= 12:
                protected[ans.casefold()] = "reference"
    docids = set()
    bodies = set()
    for base in (HISTORY, WORK):
        for f in (base / "receipts").glob("*.json"):
            op = read(f)
            chunks = [r["snippet"] for r in op.get("docs", [])]
            docids.update(str(r["docid"]).casefold() for r in op.get("docs", []))
            if op.get("request", {}).get("name") == "read_document" and op.get("ok"):
                payload = json.loads(op["text"])
                chunks.append(payload["text"])
                docids.add(str(payload["docid"]).casefold())
            for raw in chunks:
                clean = raw.strip().casefold()
                if len(clean) >= 100:
                    bodies.add(clean[:100])
    outfiles = [
        f
        for d in directories
        for f in d.iterdir()
        if f.is_file()
        and f.suffix in (".jsonl", ".json", ".md")
        and f.name not in ("manifest.json", "privacy_check.json")
    ]
    for f in outfiles:
        text = f.read_text(encoding="utf8")
        assert not re.search(
            r"\bsk-[A-Za-z0-9_-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----", text
        ), rel(f)
        parts = (
            [text]
            if f.suffix == ".md"
            else list(strings(read(f) if f.suffix == ".json" else lines(f)))
        )
        content = "\n".join(parts).casefold()
        for val, kind in protected.items():
            if val in content:
                raise ValueError("Private " + kind + " match in " + rel(f))
        # Whole numeric strings can also be ordinary counters or page offsets.
        # Use field types for short numeric answers and low-entropy IDs.
        fields = {v.casefold() for v in parts}
        if fields & {d for d in docids if len(d) > 9}:
            raise ValueError("Raw document identity in " + rel(f))
        # Fixed 100-character windows exclude hashes, table breakpoints and routine metadata.
        for line in parts:
            low = line.casefold()
            if any(low[i : i + 100] in bodies for i in range(len(low) - 99)):
                raise ValueError("Body excerpt in " + rel(f))
    dump_json(
        destination / "privacy_check.json",
        {
            "public_files_scanned": len(outfiles),
            "private_question_or_long_reference_strings": len(protected),
            "distinct_document_prefixes_checked": len(bodies),
            "sensitive_field_names_checked": sorted(blocked),
            "key_pattern_matches": 0,
            "private_text_matches": 0,
            "short_numeric_references": "Protected by output field schema; ordinary metric values can equal a short numeric answer.",
        },
    )


def check_raw_scope():
    from fd9_qwen_common import ARMS, digest, filehash, slots
    from fd9_qwen_model import records

    manifest = read(WORK / "system/first-answers-sealed.json")
    frozen = read(P / "asset_freeze.json")
    model = read(P / "model.lock.json")
    calls = records()
    assert set(manifest["runs"]) == {f"qwen-{z['case']}-{z['arm']}" for z in slots()}
    assert all(
        filehash(WORK / "runs" / (i + ".json")) == h
        for i, h in manifest["runs"].items()
    )
    assert all(v.get("status") for v in calls)
    boundary = utc_seconds(manifest["utc"])
    actor_calls = defaultdict(list)
    stage_counts = Counter()
    for v in calls:
        if v["phase"] == "validation":
            assert v["role"] in ("actor", "terminal")
            run, suffix = v["id"].rsplit("-", 1)
            assert run in manifest["runs"] and re.fullmatch(r"d[0-9]+|close", suffix)
            assert utc_seconds(v["end_utc"]) <= boundary
            actor_calls[run].append(v)
        if v["phase"] in ("grading", "analysis"):
            assert utc_seconds(v["start_utc"]) >= boundary
            stage_counts[v["phase"]] += 1
    totals = Counter()
    user_messages = defaultdict(set)
    case_arms_with_wire = defaultdict(set)
    for slot in slots():
        case, arm = slot["case"], slot["arm"]
        run = f"qwen-{case}-{arm}"
        r = read(WORK / "runs" / (run + ".json"))
        assert r["case"] == case and r["arm"] == arm in ARMS
        assert r["turns"] <= 50 and r["operations"] == len(r["ops"]) <= 50
        assert r["system_sha256"] == frozen["arms"][arm]["system_sha256"]
        assert r["config_sha256"] == digest(model["config"])
        for rec in actor_calls[run]:
            wire = read(WORK / "http" / (rec["id"] + ".request.json"))
            messages = wire["messages"]
            assert digest(messages[:2]) == r["base_sha256"]
            assert [m["role"] for m in messages[:2]] == ["system", "user"]
            assert hashlib.sha256(messages[0]["content"].encode()).hexdigest() == r["system_sha256"]
            user_messages[case].add(digest(messages[1]))
            case_arms_with_wire[case].add(arm)
            log = read(WORK / "checkpoints" / (rec["id"] + ".context.json"))
            assert digest(messages) == log["projected_sha256"]
            if rec["role"] == "actor":
                assert digest(wire["tools"]) == r["schemas_sha256"]
            else:
                assert not wire.get("tools")
            totals["actor_or_terminal_wires"] += 1
        seen = set()
        turn = -1
        for op in r["ops"]:
            raw = read(WORK / "receipts" / (op["id"] + ".json"))
            req = raw["request"]
            assert op["run"] == run and op["case"] == case and op["arm"] == arm
            assert digest(raw) == op["receipt_sha256"]
            assert hashlib.sha256(raw["text"].encode()).hexdigest() == op["visible_sha256"]
            if turn != op["turn"]:
                assert op["turn"] > turn
                turn = op["turn"]
                already_visible = frozenset(seen)
            assert digest(sorted(already_visible)) == req["seen_sha256"]
            if op["name"] == "search" and op["ok"]:
                seen.update(str(d["docid"]) for d in raw["docs"])
            if op["name"] == "read_document" and op["ok"]:
                assert req["args"]["docid"] in already_visible
                totals["successful_reads_of_previously_seen_docs"] += 1
            totals["branch_owned_tool_receipts"] += 1
    assert all(len(v) == 1 for v in user_messages.values())
    return {
        "frozen_runs": len(manifest["runs"]),
        "questions_with_identical_user_message_across_all_four_arms": sum(
            arms == set(ARMS) for arms in case_arms_with_wire.values()
        ),
        "actor_branches_with_recorded_requests": sum(bool(v) for v in actor_calls.values()),
        "first_answers_seal_utc": manifest["utc"],
        "grading_and_analysis_requests_after_first_answer_seal": dict(stage_counts),
        "totals": dict(totals),
        "new_remote_calls": sum(v["remote_requests"] for v in calls),
    }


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
    assert all("final_answer_sha256" not in z and len(z["run_sha256"]) == 64 for z in rows)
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
    supplement = read(P / "calibration_supplement.json")
    supplemental_grades = read(R / "engineering_checks.json")[
        "unsupported_correct_calibration_supplement"
    ]
    assert len(supplement["original_eight"]) == 8 and supplemental_grades[
        "registration_sha256"
    ] == hashfile(P / "calibration_supplement.json")
    assert (
        {v["source"] for v in supplemental_grades["rows"]}
        == set(supplement["supplement"])
        == {"S28-r1", "S28-r3"}
    )
    operations = lines(R / "tool_calls.redacted.jsonl")
    assert (
        len(operations)
        == len({o["id"] for o in operations})
        == sum(r["operations"] for r in rows)
    )
    by_run = defaultdict(list)
    for o in operations:
        assert all(
            re.fullmatch("[0-9a-f]{64}", o[k])
            for k in ("call_sha256", "args_sha256", "visible_sha256", "receipt_sha256")
        )
        by_run[o["run"]].append(o)
    for r in rows:
        ops = by_run[r["run"]]
        assert [o["step"] for o in ops] == list(range(1, r["operations"] + 1))
        assert all(o["case"] == r["case"] and o["arm"] == r["arm"] for o in ops)
        seen = set()
        for _, segment in groupby(ops, key=lambda o: o["turn"]):
            batch = list(segment)
            assert all(
                o["document_sha256"] in seen
                for o in batch
                if o["name"] == "read_document" and o["ok"]
            )
            seen.update(
                d["document_sha256"]
                for o in batch if o["name"] == "search" and o["ok"]
                for d in o["ranks"]
            )
    branch_check = read(R / "branch_verification.json")
    sealed_at = utc_seconds(branch_check["first_answers_seal_utc"])
    assert branch_check["frozen_runs"] == 96 and branch_check["new_remote_calls"] == 0
    assert branch_check["original_source_runs_reverified_on_seal"] == 90
    assert branch_check["original_reviews_reverified_on_seal"] == 13
    assert branch_check["original_paid_wires_reverified_on_seal"] == 1658
    assert branch_check["original_source_import_lock_sha256"] == hashfile(P / "source_import.lock.json")
    assert branch_check["installed_model_and_retrieval_files_reverified_on_seal"]
    assert branch_check["totals"].get("branch_owned_tool_receipts", 0) == len(operations)
    assert branch_check["totals"].get("successful_reads_of_previously_seen_docs", 0) == sum(
        o["name"] == "read_document" and o["ok"] for o in operations
    )
    actor_calls = [c for c in calls if c["phase"] == "validation"]
    assert branch_check["totals"]["actor_or_terminal_wires"] == len(actor_calls)
    assert all(utc_seconds(c["end_utc"]) <= sealed_at for c in actor_calls)
    assert all(utc_seconds(c["start_utc"]) >= sealed_at for c in calls if c["phase"] in ("grading", "analysis"))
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
    elif sys.argv[1:] == ["verify-deployment"]:
        verify_deployment()
    else:
        raise SystemExit(
            "Use fd9_qwen.py for local research commands, or fd9_qwen_release.py verify for the public release."
        )
