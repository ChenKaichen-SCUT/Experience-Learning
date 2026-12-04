"""One evidence-backed record per proposed slot, including candidates that failed validation."""

from collections import Counter
from datetime import datetime
from common import jsonl, table
from fd7_paths import FD, R, ARMS, read, digest
from fd7_study import observed
from fd6_report import sums
from fd7_learn import D


def duration(a, b):
    return round(
        (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds(), 4
    )


def validation(reason):
    if not reason:
        return None
    if reason.startswith("KeyError"):
        return "missing_key_or_removed_asset"
    s = reason.lower()
    if (
        "source-specific" in s
        or "instance" in s
        or "task-specific" in s
        or "verbatim" in s
        or "source identifier" in s
    ):
        return "instance_specific"
    if "fixture" in s:
        return "fixture_failed"
    if "schema" in s:
        return "invalid_schema"
    if "sandbox" in s or "unsupported" in s or "forbidden" in s:
        return "interface_or_sandbox"
    return reason.split(":")[0]


def align(calls):
    rows = []
    flat = []
    base = observed(read(FD / "frozen/baseline-T07.json"))
    for p in sorted(D.glob("*.outcome.json")):
        z = read(p)
        k = z["id"]
        source = z["case"]

        def load(ext):
            return read(D / (k + "." + ext + ".json"))

        test, prop, pre, plan, obs = (
            load(s) for s in ("tests", "proposal", "pretest", "plan", "observation")
        )
        diagnosis = read(FD / "reviewer" / (k + ".diagnosis.json"))
        assert (
            pre["proposal_sha256"] == digest(prop) and pre["utc"] <= test["started_utc"]
        )
        tab = [
            x
            for x in calls
            if (x.get("run") == k or (x.get("run") or "").startswith(k + "-"))
            and x["phase"] != "postfreeze_audit"
        ]
        cost = sums(tab)
        err = validation(test["validation_error"])
        ev = test.get("fixed_event")
        live = test.get("source_execution") or {}
        changed = test.get("source_observable_effect")
        guard = test.get("normal_events") or {}
        prot = test.get("success_protection") or {}
        future = test.get("future_pair") or []
        route = z["routes"]
        asset = test["asset"]
        changes = prop.get("changes") or {}
        effect = (
            "not_executed"
            if err
            else "fixed_batch_restored"
            if ev and changed
            else "fixed_batch_unchanged"
            if ev
            else "source_field_and_answer"
            if changed
            else "source_target_unmet"
        )
        effective = bool(
            changed
            and guard.get("all_passed")
            and (
                prot.get("ordinary_visible")
                and prot.get("correct") is True
                and prot.get("field") == "supported"
            )
        )
        assert effective == bool(z["eligible"])
        reason = err or (
            "retained"
            if z["accepted"]
            else "failed_normal_guard"
            if guard and not guard["all_passed"]
            else "failed_success_protection"
            if guard and not effective
            else "model_did_not_retain"
            if effective
            else "no_verified_source_gain"
        )
        scope = (
            pre["scope"]
            if pre.get("scope") in ("fixed_input", "future_generation", "neither")
            else "unspecified"
        )
        target = diagnosis["claimed_target"]
        row = {
            "method": z["arm"],
            "source": source,
            "repeat": z["repeat"],
            "slot": z["slot"],
            "diagnosis_event": diagnosis["event_type"],
            "diagnosis_supported": diagnosis["level"],
            **{"route_" + a: int(a in route) for a in "ETWN"},
            "artifact_sha256": z["asset_sha256"] if not err else None,
            "claimed_target": target,
            "scope": scope,
            "pretest_sha256": z["pretest_sha256"],
            "actual_effect": effect,
            "original_contract": "batch_stopped_before_dispatch"
            if source == "F04"
            else "field_" + base["field"],
            "candidate_contract": None
            if err
            else ev["batch_complete"]
            if ev
            else changed,
            "normal_guard": guard.get("all_passed"),
            "first_correct_visible": live.get("correct")
            if live.get("ordinary_visible")
            else None,
            "field_supported": (live["field"] == "supported") if live else None,
            "complete_support": (
                live["field"] == "supported" and live["relations"] == "complete"
            )
            if live
            else None,
            "accepted": z["accepted"],
            "reason": reason,
            "api_requests": cost["http"],
            "input_tokens": cost["input"],
            "output_tokens": cost["output"],
            "cost_usd": cost["usd_known"]
            if cost["usd_usage_interval"][0] == cost["usd_usage_interval"][1]
            else None,
            "wall_seconds": duration(z["start_utc"], z["end_utc"]),
            "local_effect": changed,
            "eligible": effective,
            "aligned_verified": bool(target == "same_event" and changed),
            "exact_diagnosis_tested_unchanged": bool(
                diagnosis["level"] == "exact" and changed is False
            ),
            "cost_low_usd": cost["usd_usage_interval"][0],
            "cost_high_usd": cost["usd_usage_interval"][1],
        }
        flat.append(row)
        gd = FD / "replays" / (k + "-development.json")
        detail = {
            "id": k,
            "prediction_sealed_utc": pre["utc"],
            "test_start_utc": test["started_utc"],
            "end_utc": z["end_utc"],
            "proposal_sha256": digest(prop),
            "changes_sha256": digest(changes),
            "actual_assets_sha256": digest(asset) if not err else None,
            "check": (plan.get("check") or {}).get("kind", "none"),
            "check_sha256": digest(obs),
            "check_error": bool(obs.get("error")),
            "inspection_seconds_if_recorded": obs.get(
                "seconds", (obs.get("retrieval") or {}).get("seconds")
            ),
            "inspection_access_count": len(obs.get("accesses", [])),
            "inspection_allowed_reads": sum(
                v["allowed"] for v in obs.get("accesses", [])
            ),
            "fixture_trace_sha256": digest(test["checks"]),
            "fixture_checks": len(test["checks"]),
            "proposed_tool_additions": len(changes.get("tools") or []),
            "proposed_tool_removals": len(changes.get("remove_tools") or []),
            "proposed_workflow_removal": bool(
                (changes.get("workflow") or {}).get("remove")
            ),
            "executable_tools": list(asset["tools"]) if not err else [],
            "executable_workflow": bool(asset["workflow"]) if not err else None,
            "workflow_code_sha256": digest(asset["workflow"]["code"])
            if not err and asset["workflow"]
            else None,
            "source_replay": ev,
            "source_live": live or None,
            "independent_first_window_field_location": test.get(
                "source_field_location"
            ),
            "future_generation_pair": future,
            "normal": guard,
            "guard_failures": [
                i["id"]
                for i in read(gd)
                if i.get("required", True) and not i["guard_pass"]
            ]
            if gd.exists()
            else [],
            "protection": prot,
            "diagnosis_quote_authenticated": diagnosis["quote_authenticated"],
            "decision": z["decision"]
            if z["decision"] in ("retain", "revise", "discard", "no_change")
            else "unrecognized",
            "cost": cost,
            "postfreeze_review_included_in_candidate_cost": False,
        }
        rows.append({**row, **detail})
    table(R / "repair_alignment.csv", list(flat[0]), flat)
    jsonl(R / "diagnosis_attempts.redacted.jsonl", rows)
    summary = {}
    for case in ("F04", "T07"):
        summary[case] = {}
        for a in ARMS:
            g = [r for r in rows if r["source"] == case and r["method"] == a]
            reps = []
            for i in sorted({r["repeat"] for r in g}):
                rr = sorted((r for r in g if r["repeat"] == i), key=lambda x: x["slot"])
                first = next((r["slot"] for r in rr if r["eligible"]), None)
                subset = [o for o in rr if first is None or o["slot"] <= first]
                subset_ids = {t["id"] for t in subset}
                charged = [
                    x
                    for x in calls
                    if x["phase"] != "postfreeze_audit"
                    and any(
                        x.get("run") == k or (x.get("run") or "").startswith(k + "-")
                        for k in subset_ids
                    )
                ]
                reps.append(
                    {
                        "repeat": i,
                        "proposals": len(rr),
                        "first_slot_pass": rr[0]["eligible"],
                        "last_slot_pass": rr[-1]["eligible"],
                        "ever_pass": first is not None,
                        "first_effective_slot": first,
                        "cost_through_first_pass_or_last": sums(charged),
                        "retained": any(t["accepted"] for t in rr),
                        "independent_tasks": 1,
                    }
                )
            summary[case][a] = {
                "repeats": reps,
                "n_repeats": len(reps),
                "first_pass": sum(t["first_slot_pass"] for t in reps),
                "ever_pass": sum(t["ever_pass"] for t in reps),
                "retained": sum(t["retained"] for t in reps),
                "candidates": len(g),
                "diagnoses": dict(Counter(t["diagnosis_supported"] for t in g)),
                "exact_but_tested_unchanged": sum(
                    t["exact_diagnosis_tested_unchanged"] for t in g
                ),
                "exact_but_unexecuted": sum(
                    t["diagnosis_supported"] == "exact"
                    and t["actual_effect"] == "not_executed"
                    for t in g
                ),
                "exact_changed_but_ineligible": sum(
                    t["diagnosis_supported"] == "exact"
                    and t["local_effect"] is True
                    and not t["eligible"]
                    for t in g
                ),
                "verified_same_event_claim_and_effect": sum(
                    t["aligned_verified"] for t in g
                ),
                "verified_local_effect": sum(t["local_effect"] is True for t in g),
                "eligible_slots": sum(t["eligible"] for t in g),
            }
    return summary
