"""Export paired outcomes, conditional opportunities, real receipts and timings from the FD2 run."""

import json
import subprocess
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal

from common import ART, ROOT, canonical, dump, jsonl, read, sha, table
from fd2_control import FD, PROTO, REPORT, rows
from fd2_http import search_schema
from fd2_trace_review import trace

BASE = "714b3cc0ec83c41a0cee29a9fc40d17bc242e510"
D = Decimal


def interval(start, end):
    dur = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()
    return {"start_utc": start, "end_utc": end, "wall_seconds": round(dur, 3)}


def date(unix):
    return datetime.fromtimestamp(unix, UTC).isoformat()


def known(rows_):
    return sum(
        (
            D(str(r["known_cost_usd"]))
            for r in rows_
            if r.get("known_cost_usd") is not None
        ),
        D(0),
    )


def held(rows_):
    return sum(
        (D(str(r["reserved_usd"])) for r in rows_ if r.get("known_cost_usd") is None),
        D(0),
    )


def counts(items, key):
    return dict(sorted(Counter(r[key] for r in items).items()))


def transition(o, m):
    if o is None or m is None:
        return "unknown"
    return (
        ("correct" if o else "incorrect") + "_to_" + ("correct" if m else "incorrect")
    )


def clean_actions(actions):
    return [
        {k: v for k, v in a.items() if k not in ("query", "windows")}
        | {
            "windows": [
                {k: v for k, v in w.items() if k != "snippet"} for w in a["windows"]
            ]
        }
        for a in actions
    ]


def arm_result(case, arm, http, search, review):
    rid = case + "-" + arm
    local = FD / "runs" / (rid + ".trajectory.json")
    rhttp = [r for r in http if (r.get("case"), r.get("arm")) == (case, arm)]
    rsearch = [r for r in search if (r.get("case"), r.get("arm")) == (case, arm)]
    result = {
        "status": "not_started",
        "correct": None,
        "support": "unknown",
        "search_attempts": len(rsearch),
        "decision_http_attempts": sum(r["purpose"] == "actor" for r in rhttp),
        "terminal_http_attempts": sum(r["purpose"] == "terminal" for r in rhttp),
        "judge_http_attempts": sum(r["purpose"] == "judge" for r in rhttp),
        "known_cost_usd_including_judge": float(known(rhttp)),
        "unsettled_holds_usd": float(held(rhttp)),
        "model_tokens_including_judge": sum(
            (r.get("usage") or {}).get("total_tokens", 0) for r in rhttp
        ),
        "checkpoint_seen": sum(r.get("checkpoint_seen", False) for r in rhttp),
        "raw_run_sha256": None,
        "private_run_locator": None,
        "final_sha256": None,
        "elapsed_seconds": None,
        "scored": False,
        "end_reason": "unstarted",
    }
    if not local.exists():
        if rhttp or rsearch:
            result.update(status="interrupted", end_reason="no_terminal_record")
        return result, []
    run = read(local)
    judge_file = FD / "scoring" / (rid + ".judgment.json")
    judge = read(judge_file) if judge_file.exists() else {}
    if judge and judge["trajectory_sha256"] != sha(local.read_bytes()):
        raise ValueError("Graded a different run")
    result.update(
        status=run["status"],
        correct=judge.get("correct"),
        grading=judge.get("method"),
        scored=judge.get("correct") is not None,
        support=review["support"],
        evidence_summary=review["final_evidence"],
        elapsed_seconds=run["seconds"],
        raw_run_sha256=sha(local.read_bytes()),
        private_run_locator=".local/fd2/runs/" + local.name,
        final_sha256=sha(run["final_text"].encode()) if run["final_text"] else None,
        start_utc=run["start_utc"],
        end_utc=run["end_utc"],
        end_reason=run["fault"] or run["official_status"],
        real_decisions=run["turns"],
        initial_question_sha256=sha(run["core_trajectory"]["question"].encode()),
    )
    judged = judge.get("correct")
    events = []
    annotations = {}
    for group in review["groups"]:
        for t in group["turns"]:
            if t in annotations:
                raise ValueError("Duplicate reviewer annotation")
            annotations[t] = {k: v for k, v in group.items() if k != "turns"}
    for e in trace(case, arm)["decisions"]:
        x = e["turn"]
        if str(x) not in annotations:
            raise ValueError("Missing semantic review: " + rid + " #" + str(x))
        events.append(
            {
                **e,
                "case": case,
                "arm": arm,
                "correct": judged,
                "actions": clean_actions(e["actions"]),
                "review": annotations.pop(str(x)),
            }
        )
    if annotations:
        raise ValueError("Review refers to nonexistent decision")
    return result, events


def export_pairs(samples, http, search):
    reviews = read(PROTO / "task_review.json")
    pairs = []
    events = []
    for s in samples:
        case = s["case"]
        arms = {}
        for arm in s["order"]:
            arms[arm], extra = arm_result(
                case, arm, http, search, reviews.get(case + "-" + arm, {})
            )
            events.extend(extra)
        o, m = arms["O"], arms["M"]
        t = transition(o["correct"], m["correct"])
        firsts = {
            a: next((r for r in http if r["id"] == case + "-" + a + "-t01"), {})
            for a in arms
        }
        both = all(firsts.values())
        initial = {
            a: [
                q["query_sha256"]
                for q in next(
                    (
                        e["actions"]
                        for e in events
                        if e["case"] == case and e["arm"] == a and e["turn"] == 1
                    ),
                    [],
                )
            ]
            for a in arms
        }
        pairs.append(
            {
                "case": case,
                "question_sha256": s["question_sha256"],
                "execution_order": s["order"],
                "arms": arms,
                "transition": t,
                "same_initial_payload": firsts["O"].get("request_sha256")
                == firsts["M"].get("request_sha256")
                if both
                else None,
                "same_first_turn_query_sequence": initial["O"] == initial["M"]
                if both
                else None,
                "eligible_for_net_change": t != "unknown",
            }
        )
    jsonl(REPORT / "paired_results.jsonl", pairs)
    jsonl(REPORT / "decision_events.redacted.jsonl", events)
    counts_ = []
    for arm in ("O", "M"):
        for outcome in (True, False, None, "all"):
            obs = [
                e
                for e in events
                if e["arm"] == arm and (outcome == "all" or e["correct"] is outcome)
            ]
            states = Counter(e["review"]["opportunity"] for e in obs)
            uses = sum(
                e["review"]["opportunity"] == "yes"
                and e["review"]["used_anchor"] is True
                for e in obs
            )
            denominator = states["yes"]
            counts_.append(
                {
                    "arm": arm,
                    "answer_outcome": {
                        True: "correct",
                        False: "incorrect",
                        None: "unknown",
                        "all": "all",
                    }[outcome],
                    "distinct_tasks": len({e["case"] for e in obs}),
                    "observed_decisions": len(obs),
                    "eligible_decisions": denominator,
                    "known_no_opportunity": states["no"],
                    "uncertain_opportunity": states["uncertain"],
                    "forced_terminal_no_search_option": states["closing"],
                    "used_linked_anchor_when_eligible": uses,
                    "use_fraction_when_eligible": round(uses / denominator, 4)
                    if denominator
                    else "",
                    "evidence_new_for_missing_relation": sum(
                        e["review"].get("direct_gain") is True for e in obs
                    ),
                }
            )
    table(REPORT / "behavior_counts.csv", list(counts_[0]), counts_)
    return pairs, events


def resource_summary():
    data = read(FD / "system/loaded.json")
    ready = read(FD / "system/ready.json")
    first = read(FD / "system/first_stop/retriever_preflight.json")
    decision = read(PROTO / "intervention_decision.json")
    lock = read(PROTO / "sources.lock.json")
    fixture = read(FD / "system/artifact_preflight.json")
    records = [r for r in rows("search") if r["purpose"] == "calibration"]
    snapshots = (
        read(FD / "system/resources_during_run.json")
        if (FD / "system/resources_during_run.json").exists()
        else []
    )
    dump(
        REPORT / "retriever_preflight.json",
        {
            "status": "live_calibrated",
            "starting_host": first["starting_host"],
            "historical_id_lookup_only": fixture,
            "actual_service": data,
            "actual_exposed_tool": read(FD / "system/tool_schema.json"),
            "readiness": ready,
            "observed_resource_samples": snapshots,
            "actual_calibration_latencies_seconds": [
                r["latency_seconds"] for r in records
            ],
            "retrieval_sources": lock["retrieval_resources"],
            "file_checks": "download_inventory.json",
            "first_transfer_period": "first_transfer_snapshot.json",
            "resumed_utc": read(FD / "system/resumed.json")["resumed_utc"],
            "maximum_planned_actor_searches": 72,
            "max_with_three_calibrations_and_four_local_replays": 79,
            "initial_stop_superseded_by_user": True,
        },
    )
    dump(
        PROTO / "config.redacted.json",
        {
            "finder_revision": lock["finder_code"]["revision"],
            "tevatron_revision": lock["tevatron_revision"],
            "manual": {
                "source": "experience/deepseek/finder.md",
                "bytes": (ART / "experience/deepseek/finder.md").stat().st_size,
                "sha256": sha((ART / "experience/deepseek/finder.md").read_bytes()),
                "learned_entries": 16,
                "stages": ["FIND", "VERIFY", "DECIDE"],
            },
            "provider_observed": read(FD / "system/provider.json"),
            "provider_format": read(FD / "system/format_ok.json"),
            "wire_tool_sha256": sha(canonical(search_schema())),
            "actual_retrieval": {
                "model": "Qwen/Qwen3-Embedding-8B",
                "pooling": "eos",
                "normalize": True,
                "query_prefix": "fixed upstream default",
                "query_max_length": 8192,
                "top_k": 5,
                "tokenizer": "Qwen/Qwen3-0.6B",
                "snippet_tokens": 512,
                "transport": "sse",
                "bind": "127.0.0.1",
                "get_document": False,
                "cache": False,
                "index_device": data["faiss_device"],
                "precision": data["model_dtype"],
                "mcp_tools": ready["tools"],
                "attention": "sdpa",
                "placement": data["model_placement"],
            },
            "actor": "original SearchAgent.arun, official prompts and MCPToolBuilder, DeepSeek wire adapter, one common no-tool final when capped",
            "shared_environment_patch_sha256": sha(
                (ROOT / "patches/fd2_environment.patch").read_bytes()
            ),
            "intervention": decision,
            "local_scoring": "Independent original BCP parser/template. No actor receives evaluation inputs.",
            "private_paths": {
                "raw_model_wire": ".local/fd2/http/<id>.{request,response}.json",
                "retrieval": ".local/fd2/retrievals/<id>.json",
                "arm": ".local/fd2/runs/<case>-<arm>.trajectory.json",
                "judge": ".local/fd2/scoring/<case>-<arm>.judgment.json",
                "accounting": ".local/fd2/ledger/attempts.sqlite",
            },
        },
    )


def export():
    plan = read(PROTO / "plan.json")
    samples = read(PROTO / "sample_manifest.redacted.json")["cases"]
    calls = rows("http")
    search = rows("search")
    jsonl(REPORT / "calls.redacted.jsonl", calls)
    jsonl(REPORT / "search_calls.redacted.jsonl", search)
    pairs, events = export_pairs(samples, calls, search)
    resource_summary()
    statuses = [a for p in pairs for a in p["arms"].values()]
    tr = Counter(p["transition"] for p in pairs)
    transitions = {
        k: tr[k]
        for k in (
            "incorrect_to_correct",
            "correct_to_incorrect",
            "incorrect_to_incorrect",
            "correct_to_correct",
            "unknown",
        )
    }
    at = read(FD / "system/report_cut.json")["report_snapshot_utc"]
    service = read(FD / "system/service_process.json")
    ready = read(FD / "system/ready.json")
    first = read(REPORT / "first_transfer_snapshot.json")
    inv = read(REPORT / "download_inventory.json")
    logs = {
        p.name: interval(date(p.stat().st_birthtime), date(p.stat().st_mtime))
        for p in [*sorted(FD.glob("deps-*.log")), FD / "system/torch-install.log"]
    }
    started = [a for a in statuses if a.get("start_utc")]
    phases = {
        "model_data_first_window": interval(
            date((FD / "data/model").stat().st_birthtime), first["prior_stop_utc"]
        ),
        "transfer_pause": interval(first["prior_stop_utc"], first["resume_utc"]),
        "resumed_download_and_verify": interval(
            first["resume_utc"], inv["last_transfer_check_utc"]
        ),
        "dependency_install_log_intervals": logs,
        "service_launch_to_ready": interval(service["start_utc"], ready["ready_utc"]),
        "elapsed_preparation_including_user_pause": interval(
            plan["preflight_utc"], ready["ready_utc"]
        ),
        "four_local_searches": interval(
            min(r["start_utc"] for r in search if r["purpose"] == "local_replay"),
            max(r["finished_utc"] for r in search if r["purpose"] == "local_replay"),
        ),
        "blind_review_and_freeze": interval(
            max(r["finished_utc"] for r in search if r["purpose"] == "local_replay"),
            read(PROTO / "intervention_decision.json")["decided_utc"],
        ),
        "actor_and_judging_window": interval(
            min(a["start_utc"] for a in started),
            max(
                [a["end_utc"] for a in started]
                + [r["finished_utc"] for r in calls if r["purpose"] == "judge"]
            ),
        )
        if started
        else None,
        "entire_wall_to_report_snapshot": interval(plan["preflight_utc"], at),
    }
    if phases["actor_and_judging_window"]:
        phases["analysis_after_last_arm_to_report_snapshot"] = interval(
            phases["actor_and_judging_window"]["end_utc"], at
        )
    finished = sum(
        a["status"] in ("completed", "budget_final", "natural_no_answer")
        for a in statuses
    )
    tot = known(calls)
    hold = held(calls)
    summary = {
        "currency": "USD",
        "hard_limit_usd": plan["budget_usd"],
        "known_cost_usd": float(tot),
        "unsettled_holds_usd": float(hold),
        "actual_exposure_upper_usd": float(tot + hold),
        "maximum_spent_plus_pending_usd": float(
            max(
                D(str(r["prior_exposure_usd"])) + D(str(r["reserved_usd"]))
                for r in calls
            )
        ),
        "scheduled_final_and_grading_reserve_usd": plan["final_and_grading_floor_usd"],
        "deepseek_http_attempts": len(calls),
        "http_by_purpose": counts(calls, "purpose"),
        "known_cost_by_purpose_usd": {
            p: float(known([r for r in calls if r["purpose"] == p]))
            for p in sorted({r["purpose"] for r in calls})
        },
        "charged_token_totals": {
            k: sum((r.get("usage") or {}).get(k, 0) for r in calls)
            for k in (
                "prompt_tokens",
                "prompt_cache_hit_tokens",
                "prompt_cache_miss_tokens",
                "completion_tokens",
                "total_tokens",
            )
        },
        "real_search_attempts": len(search),
        "real_searches_by_purpose": counts(search, "purpose"),
        "tool_attempt_cap": plan["search_attempts"],
        "planned_pairs": len(samples),
        "planned_arms": len(statuses),
        "started_arms": len(started),
        "completed_trajectories": finished,
        "scored_arms": sum(a["scored"] for a in statuses),
        "infrastructure_interrupted": sum(
            a["status"] in ("infrastructure_error", "interrupted") for a in statuses
        ),
        "not_started": sum(a["status"] == "not_started" for a in statuses),
        "scored_pairs": sum(tr.values()) - tr["unknown"],
        "transitions": transitions,
        "net_improvement": tr["incorrect_to_correct"] - tr["correct_to_incorrect"]
        if tr["unknown"] == 0
        else None,
        "unique_resource_file_bytes": sum(f["received_bytes"] for f in inv["files"]),
        "unpriced": [
            "network including retries",
            "disk storage",
            "electricity and local CPU/GPU time",
            "analysis and publication",
        ],
        "phases": phases,
        "time_amendment": "protocol/fd2/timing_amendment.json",
        "interval_note": "UTC timestamps; intervals can overlap; the report cut precedes git publication.",
    }
    dump(REPORT / "cost_summary.json", summary)
    previous = json.loads(
        subprocess.check_output(
            ["git", "-C", str(ROOT), "show", BASE + ":project_state.json"]
        )
    )
    complete = summary["scored_pairs"] == len(samples)
    dump(
        ROOT / "project_state.json",
        {
            "completed_stage": "FD2" if complete else "FD1",
            "last_attempted_stage": "FD2",
            "status": "stopped_after_FD2" if complete else "partial_FD2",
            "previous_stage": previous,
            "fd2": {
                "retriever_calibrated": True,
                "local_queries_executed": 4,
                "original_query_source": "FD1 recovered receipts",
                "checkpoint_frozen": True,
                "planned_pairs": len(samples),
                "scored_pairs": summary["scored_pairs"],
                "trajectories": finished,
                "transitions": transitions,
                "stop_reason": read(FD / "system/closed.json")["reason"],
                "sealed_utc": read(FD / "system/closed.json")["sealed_utc"],
                "model_cost_usd": float(tot),
                "holds_usd": float(hold),
                "report": "reports/fd2/summary.md",
                "ledger": "reports/fd2/calls.redacted.jsonl",
                "manifest": "reports/fd2/manifest.json",
                "evidence": "direct same-prefix retrieval plus small stochastic from-scratch paired development runs",
            },
            "next_stage": None,
            "next_stage_authorized": False,
        },
    )
    print("FD2 paired/cohort/accounting export", transitions, float(tot), len(search))


if __name__ == "__main__":
    export()
