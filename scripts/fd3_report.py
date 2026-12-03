"""Join immutable first answers, short paired continuations, independent readings, and billing receipts."""

import json
import subprocess
from collections import Counter
from decimal import Decimal as D

from common import ROOT, dump, jsonl, read, sha, table
from fd3_control import rows
from fd3_inspect import inspect
from fd3_paths import BASE, FD, REPORT, P, epoch


def optional(path, default):
    return read(path) if path.is_file() else default


def known(receipts):
    return sum(
        (
            D(str(x["known_cost_usd"]))
            for x in receipts
            if x.get("known_cost_usd") is not None
        ),
        D(0),
    )


def holds(receipts):
    return sum(
        (
            D(str(x["reserved_usd"]))
            for x in receipts
            if x.get("known_cost_usd") is None
        ),
        D(0),
    )


def outcome(run, grade):
    if run is None:
        return "not_started"
    if (
        run["status"] not in ("completed", "budget_final", "natural_no_answer")
        or not run.get("final_text")
        or grade.get("correct") is None
    ):
        return "unknown"
    return "correct" if grade["correct"] else "incorrect"


def record(case, arm, http, ss, notes):
    rid = case + "-" + arm
    path = FD / "runs" / (rid + ".trajectory.json")
    run = optional(path, None)
    gradepath = FD / "scoring" / (rid + ".judgment.json")
    grade = optional(gradepath, {})
    calls = [x for x in http if x.get("case") == case and x.get("arm") == arm]
    search = [x for x in ss if x.get("case") == case and x.get("arm") == arm]
    note = notes.get(rid, {})
    status = outcome(run, grade)
    if run is None and (calls or search):
        status = "unknown"
    reason = "not_started"
    if run is not None:
        if run["status"] == "truncated":
            reason = "output_truncated"
        elif run["status"] == "infrastructure_error" or run.get("fault"):
            reason = (
                "global_cutoff"
                if any(
                    k in (run.get("fault") or "").lower()
                    for k in ("phase", "cost", "time", "cutoff", "reserve")
                )
                else "infra"
            )
        elif run["status"] == "budget_final":
            reason = run["official_status"]
        else:
            reason = note.get(
                "natural_end",
                "natural_answer" if run.get("final_text") else "empty_output",
            )
    return {
        "run": rid,
        "arm": arm,
        "result": status,
        "end_reason": reason,
        "budget_final": bool(run and run["status"] == "budget_final"),
        "official_status": run["official_status"] if run else None,
        "status": run["status"] if run else None,
        "scoring": grade.get("method"),
        "search_attempts": len(search),
        "completed_searches": sum(x["status"] == "ok" for x in search),
        "decisions": sum(x["purpose"] == "actor" for x in calls),
        "forced_finals": sum(x["purpose"] == "terminal" for x in calls),
        "judge_http": sum(x["purpose"] == "judge" for x in calls),
        "known_usd": float(known(calls)),
        "unsettled_usd": float(holds(calls)),
        "model_tokens": sum(
            (x.get("usage") or {}).get("total_tokens", 0) for x in calls
        ),
        "start_utc": run["start_utc"] if run else None,
        "end_utc": run["end_utc"] if run else None,
        "seconds": run["seconds"] if run else None,
        "raw_trajectory_sha256": sha(path.read_bytes()) if run else None,
        "final_sha256": grade.get("answer_sha256"),
        "private_trajectory": ".local/fd3/runs/" + path.name if run else None,
        "private_judgment_sha256": sha(gradepath.read_bytes())
        if gradepath.exists()
        else None,
        "support": note.get("support", "not_assessed"),
        "evidence": note.get("evidence"),
        "repair_trigger": note.get("opportunity", "unknown"),
    }


def transition(o, m):
    if o not in ("correct", "incorrect") or m not in ("correct", "incorrect"):
        return "unknown"
    return o + "_to_" + m


def export():
    http = rows("http")
    search = rows("search")
    jsonl(REPORT / "calls.redacted.jsonl", http)
    jsonl(REPORT / "search_calls.redacted.jsonl", search)
    inspect()
    notes = read(P / "case_reviews.json")
    settings = read(P / "plan.json")
    plan = read(P / "repair_plan.json")
    a_end = read(FD / "system/A_end.json")
    c_end = optional(FD / "system/C_end.json", {})
    items = read(P / "sample_manifest.redacted.json")["cases"]
    baseline = []
    for item in items:
        case = item["case"]
        r = record(case, "O", http, search, notes)
        r.update(
            case=case,
            role=item["role"],
            external_stratum=item["stratum"],
            question_sha256=item["question_sha256"],
            not_started_reason=a_end["reason"]
            if r["result"] == "not_started"
            else None,
        )
        baseline.append(r)
    jsonl(REPORT / "baseline_results.jsonl", baseline)
    pairs = []
    for x in plan["cases"]:
        case = x["case"]
        arms = {k: record(case, k, http, search, notes) for k in x["order"]}
        change = transition(arms["R0"]["result"], arms["R1"]["result"])
        left_s = min(4, 50 - x["used_searches"])
        left_t = min(4, 50 - x["used_decisions"])
        pairs.append(
            {
                "case": case,
                "role": x["role"],
                "baseline_result": next(
                    r["result"] for r in baseline if r["case"] == case
                ),
                "prefix_sha256": x["prefix_sha256"],
                "original_decision_id": x["decision_id"],
                "used_searches": x["used_searches"],
                "used_decisions": x["used_decisions"],
                "new_search_cap_each": left_s,
                "new_decision_cap_each": left_t,
                "order": x["order"],
                "primary_fact": x["primary_fact"],
                "transition": change,
                "arms": arms,
                "necessary_evidence": {
                    k: notes.get(case + "-" + k, {}).get(
                        "new_primary_evidence", "unknown"
                    )
                    for k in arms
                },
                "contrast": notes.get(case + "-pair", {}),
                "stop": c_end.get("reason"),
            }
        )
    jsonl(REPORT / "repair_pairs.jsonl", pairs)
    eligible = read(P / "eligibility.json")
    jsonl(REPORT / "repair_eligibility.jsonl", eligible)
    actions = optional(P / "local_findings.json", [])
    jsonl(
        REPORT / "local_query_comparison.jsonl",
        actions
        if actions
        else [
            {
                "status": "not_run",
                "reason": plan["query_comparison_reason"],
                "real_new_searches": 0,
            }
        ],
    )
    counts = []
    for end in ("correct", "incorrect", "unknown", "not_started", "all"):
        g = [r for r in baseline if end == "all" or r["result"] == end]
        seen = [r for r in g if r["repair_trigger"] == "yes"]
        counts.append(
            {
                "first_answer": end,
                "unique_planned_qids": len(g),
                "reviewed_qids": sum(
                    r["run"] in notes and notes[r["run"]].get("reviewed", False)
                    for r in g
                ),
                "opportunity_qids": len(seen),
                "observed_behavior_qids": sum(
                    notes[r["run"]].get("behavior_observed") is True for r in seen
                ),
                "no_opportunity_qids": sum(r["repair_trigger"] == "no" for r in g),
                "unknown_opportunity_qids": sum(
                    r["repair_trigger"] == "unknown" for r in g
                ),
                "actual_searches": sum(r["search_attempts"] for r in g),
                "actual_decisions": sum(r["decisions"] for r in g),
            }
        )
    table(REPORT / "behavior_counts.csv", list(counts[0]), counts)
    stages = {}
    for a in ("A", "C"):
        ac = [r for r in http if r["account"] == a]
        stages[a] = {
            "http": len(ac),
            "known_usd": float(known(ac)),
            "unsettled_usd": float(holds(ac)),
            "cap_usd": settings["phase_caps"][a],
        }
    stages_time = {}
    for ph in ("A", "B", "C"):
        p = FD / "system" / (ph + "_started.json")
        j = FD / "system" / (ph + "_end.json")
        if p.exists():
            t = read(p)
            stop = read(j)["utc"] if j.exists() else None
            stages_time[ph] = {
                "start": t["start_utc"],
                "deadline": t["end_utc"],
                "end": stop,
                "seconds": round(epoch(stop) - epoch(t["start_utc"]), 3)
                if stop
                else None,
            }
    cut = read(FD / "system/report_cut.json")["utc"]
    pause_file = FD / "system/initial_queue_pause.json"
    if pause_file.exists():
        pause = read(pause_file)
        resume = next(
            (
                r["start_utc"]
                for r in http
                if r["purpose"] == "actor" and r["start_utc"] > pause["utc"]
            ),
            None,
        )
        stages_time["item_truncation_queue_pause"] = {
            "start": pause["utc"],
            "end": resume,
            "seconds": round(epoch(resume) - epoch(pause["utc"]), 3)
            if resume
            else None,
            "reason": pause["reason"],
            "recovery": "same queue, no resampling or additional output budget",
        }
    if "A" in stages_time:
        st = stages_time["A"]["start"]
        stages_time["0"] = {
            "start": settings["started_utc"],
            "end": st,
            "seconds": round(epoch(st) - epoch(settings["started_utc"]), 3),
        }
    last = c_end.get("utc") or a_end["utc"]
    stages_time["D_to_report_snapshot"] = {
        "start": last,
        "end": cut,
        "seconds": round(epoch(cut) - epoch(last), 3),
    }
    transitions = Counter(p["transition"] for p in pairs)
    tot = known(http)
    unpaid = holds(http)
    stat = Counter(r["result"] for r in baseline)
    summary = {
        "currency": "USD",
        "known_usd": float(tot),
        "unsettled_reservations_usd": float(unpaid),
        "final_exposure_upper_usd": float(tot + unpaid),
        "hard_cap_usd": settings["budget_usd"],
        "by_account": stages,
        "model_http_attempts": len(http),
        "model_http_cap": settings["paid_attempts"],
        "http_by_purpose": dict(Counter(x["purpose"] for x in http)),
        "search_attempts": len(search),
        "search_cap": settings["search_attempts"],
        "search_by_purpose": dict(Counter(x["purpose"] for x in search)),
        "usage": {
            k: sum((r.get("usage") or {}).get(k, 0) for r in http)
            for k in (
                "prompt_tokens",
                "prompt_cache_hit_tokens",
                "prompt_cache_miss_tokens",
                "completion_tokens",
                "total_tokens",
            )
        },
        "max_observed_spent_plus_new_hold": float(
            max(
                (
                    D(str(r["prior_exposure_usd"])) + D(str(r["reserved_usd"]))
                    for r in http
                ),
                default=D(0),
            )
        ),
        "planned_queue": len(items),
        "core": 6,
        "reserve": 2,
        "baseline_counts": {
            k: stat[k] for k in ("correct", "incorrect", "unknown", "not_started")
        },
        "planned_local_pairs": len(pairs),
        "valid_local_pairs": sum(p["transition"] != "unknown" for p in pairs),
        "pair_transitions": {
            k: transitions[k]
            for k in (
                "incorrect_to_correct",
                "correct_to_incorrect",
                "incorrect_to_incorrect",
                "correct_to_correct",
                "unknown",
            )
        },
        "net_local": transitions["incorrect_to_correct"]
        - transitions["correct_to_incorrect"],
        "phases_utc": stages_time,
        "elapsed_to_report_snapshot_seconds": round(
            epoch(cut) - epoch(settings["started_utc"]), 3
        ),
        "absolute_deadline": settings["hard_cutoff_utc"],
        "admissions": read(FD / "system/admissions.json"),
        "collection_stop": a_end["reason"],
        "repair_stop": c_end.get("reason"),
        "local_compute_storage_and_network": "not priced",
        "clock_scope": "preflight to report snapshot; Git publication verified separately",
    }
    dump(REPORT / "cost_summary.json", summary)
    previous = json.loads(
        subprocess.check_output(
            ["git", "-C", str(ROOT), "show", BASE + ":project_state.json"]
        )
    )
    status = (
        "complete"
        if stat["correct"] + stat["incorrect"] >= 6
        and (not pairs or all(p["transition"] != "unknown" for p in pairs))
        else "partial"
    )
    dump(
        ROOT / "project_state.json",
        {
            "completed_stage": "FD3" if status == "complete" else "FD2",
            "last_attempted_stage": "FD3",
            "status": status,
            "previous_stage": previous,
            "fd3": {
                "attempted_baselines": len(items) - stat["not_started"],
                "valid_first_answers": stat["correct"] + stat["incorrect"],
                "first_results": summary["baseline_counts"],
                "valid_local_pairs": summary["valid_local_pairs"],
                "mechanism_assessment": plan["mechanism"],
                "stop_reason": [a_end["reason"], c_end.get("reason")],
                "known_cost_usd": float(tot),
                "unsettled_usd": float(unpaid),
                "report": "reports/fd3/summary.md",
                "manifest": "reports/fd3/manifest.json",
            },
            "next_stage_authorized": False,
            "next_stage": None,
        },
    )
    return summary


if __name__ == "__main__":
    export()
