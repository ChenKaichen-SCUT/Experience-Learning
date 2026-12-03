"""Aggregate solely from completed private operations. Public output contains no raw model or corpus text."""

from collections import Counter
from decimal import Decimal

from common import ROOT, dump, jsonl, read, sha, write
from fd6_control import rows
from fd6_evaluate import frozen
from fd6_learn import contract_fixed
from fd6_paths import FD, LEARN, P, R, digest


def sums(calls):
    result = {
        "http": len(calls),
        "ok": 0,
        "input": 0,
        "output": 0,
        "reasoning_included_in_output": 0,
        "cache_hit": 0,
        "cache_miss": 0,
    }
    usd = cny = lo = hi = reserve = Decimal(0)
    for r in calls:
        if r["status"] == "ok":
            result["ok"] += 1
            u = r["usage"]
            for k, field in [
                ("input", "prompt_tokens"),
                ("output", "completion_tokens"),
                ("cache_hit", "prompt_cache_hit_tokens"),
                ("cache_miss", "prompt_cache_miss_tokens"),
            ]:
                result[k] += u[field]
            result["reasoning_included_in_output"] += (
                u.get("completion_tokens_details") or {}
            ).get("reasoning_tokens") or 0
            if r["cost_usd"] is not None:
                usd += Decimal(str(r["cost_usd"]))
                cny += Decimal(str(r["cost_cny"]))
            a, b = r["cost_interval_usd"]
            lo += Decimal(str(a))
            hi += Decimal(str(b))
        elif r["status"] in ("reserved", "unsettled"):
            reserve += Decimal(str(r["reserved"]["USD"]))
    result.update(
        usd_known=float(usd),
        cny_known=float(cny),
        usd_usage_interval=[float(lo), float(hi)],
        unresolved_worst_usd=float(reserve),
        total_tokens=result["input"] + result["output"],
        request_seconds_sum=round(sum(c["seconds"] for c in calls), 3),
        first_dispatch_utc=min((c["start_utc"] for c in calls), default=None),
        last_settlement_utc=max((c["end_utc"] for c in calls), default=None),
    )
    return result


def marks(x):
    if x is None:
        return "unknown"
    if x["correct"] is None:
        return "unknown"
    if x.get("abstained"):
        return "abstention"
    return "correct" if x["correct"] else "incorrect"


def pair(a, b):
    if a is None or b is None or a["correct"] is None or b["correct"] is None:
        return "unknown"
    if a["correct"] and b["correct"]:
        return "both_correct"
    if not a["correct"] and not b["correct"]:
        return "both_failed"
    if a["correct"]:
        return "regressed"
    return (
        "rescued_field_supported"
        if b["field"] == "supported"
        else "corrected_without_verified_field"
    )


def public_run(r, callrows):
    g = read(FD / "scoring" / (r["run"] + ".verified.json"))
    assert g["trajectory_sha256"] == digest(r)
    cur = [
        x
        for x in callrows
        if x.get("run") == r["run"] and x["kind"] in ("actor", "terminal")
    ]
    return {
        k: r[k]
        for k in (
            "run",
            "case",
            "arm",
            "phase",
            "prior_turns",
            "prior_operations",
            "turns",
            "operations",
            "status",
            "official_status",
            "seconds",
            "base_sha256",
            "assets_sha256",
        )
    } | {
        "correct": g["correct"],
        "outcome": marks(g),
        "grading": g["method"],
        "upstream_compatible": g["compatibility"],
        "field": g["field"],
        "relations": g["relations"],
        "witnesses": g["witnesses"],
        "visible_final": bool(r["final"]),
        "visible_final_sha256": sha(r["final"].encode()) if r["final"] else None,
        "fixed_response_dispatched_then_visible": contract_fixed(r),
        "fixed_response": bool(r["decisions"] and r["decisions"][0]["fixed"]),
        "counts": dict(Counter(x["name"] for x in r["ops"])),
        "implementations": dict(
            Counter(
                x.get("implementation")
                or (
                    "search"
                    if x["name"] == "search"
                    else "reference_or_inherited_read"
                    if x["name"] == "read_document"
                    else "transient_python"
                    if x["name"] == "run_python"
                    else "generated"
                )
                for x in r["ops"]
            )
        ),
        "failed_operations": sum(not x["ok"] for x in r["ops"]),
        "primitive_or_page_accesses": sum(x["accesses"] for x in r["ops"]),
        "verified_source_ranges": sum(x["source_spans"] for x in r["ops"]),
        "local_tool_seconds": round(sum(x["seconds"] for x in r["ops"]), 3),
        "router_invocations": len(r["routes"]),
        "router_actions": dict(Counter(i["action"] for i in r["routes"])),
        "denied_after_task_cap": len(r["denials"]),
        "actor": sums(cur),
        "trajectory_sha256": digest(r),
    }


def publish_assets():
    manifest = {}
    for a, asset in frozen().items():
        if a not in "ABC":
            continue
        dest = ROOT / "assets/fd6" / a
        entry = {
            "sha256": digest(asset),
            "sources": [],
            "files": {},
            "activated_tools": list(asset["tools"]),
        }
        for c in LEARN:
            snapshot = read(FD / "final_assets" / (a + "-" + c + ".json"))
            entry["sources"].append(
                {
                    "case": c,
                    "before": snapshot["before"],
                    "after": digest(snapshot["assets"]),
                }
            )
        for i, text in enumerate(asset["experience"], 1):
            write(dest / f"experience-{i}.md", text)
        if asset["edits"]:
            dump(dest / "edits.json", asset["edits"])
        for name, t in asset["tools"].items():
            write(dest / (name + ".py"), t["code"])
            dump(
                dest / (name + ".schema.json"),
                {k: t[k] for k in ("name", "description", "parameters")},
            )
        if asset["workflow"]:
            w = asset["workflow"]
            wp = ROOT / "patches/fd6" / a / "routing.py"
            write(wp, w["code"])
            entry["workflow_purpose"] = w["purpose"]
            entry["files"][wp.relative_to(ROOT).as_posix()] = sha(wp.read_bytes())
        for p in sorted(dest.glob("*")):
            if p.is_file():
                entry["files"][p.relative_to(ROOT).as_posix()] = sha(p.read_bytes())
        manifest[a] = entry
    dump(R / "asset_manifest.json", manifest)
    dump(
        ROOT / "patches/fd6/manifest.json",
        {
            "scope": "Arm-specific model-authored response routing. The shared sandbox adapter is controller code.",
            "active_workflows": {a: bool(frozen()[a]["workflow"]) for a in "ABC"},
            "asset_freeze_sha256": sha((P / "asset_freeze.json").read_bytes()),
        },
    )
    return manifest


def generate():
    from fd6_process_report import export, new_evidence, public_operation
    from fd6_score import score
    from fd6_visibility import audit, cross_arm

    if not (FD / "system/new_first_answers.json").exists():
        raise RuntimeError("Complete and seal first answers before report generation")
    for p in sorted((FD / "runs").glob("*.json")):
        if not (FD / "scoring" / (p.stem + ".verified.json")).exists():
            score(read(p))
    audit()
    process_counts = export()
    all_calls = rows()
    all_runs = {
        r["run"]: public_run(r, all_calls)
        for p in sorted((FD / "runs").glob("*.json"))
        for r in [read(p)]
    }
    attempts = []
    tests = []
    for p in sorted((FD / "resolved").glob("*.json")):
        if "." in p.stem:
            continue
        e = read(p)
        ident = e["id"]
        prop = read(FD / "resolved" / (ident + ".proposal.json"))
        pred = read(FD / "resolved" / (ident + ".prediction.json"))
        obs = read(FD / "resolved" / (ident + ".observation.json"))
        typ = e["problem"].split(":")[0] if e["problem"] else None
        ch = prop.get("changes") or {}
        proposed = [
            k
            for k, v in [
                ("E", ch.get("experience") or ch.get("edits")),
                ("T", ch.get("tools") or ch.get("remove_tools")),
                ("W", ch.get("workflow")),
            ]
            if v
        ] or ["N"]
        attempts.append(
            {
                k: e[k]
                for k in (
                    "id",
                    "arm",
                    "case",
                    "round",
                    "kinds",
                    "accepted",
                    "another",
                    "before",
                    "proposed_sha256",
                    "trial",
                    "guard",
                    "guard_ok",
                    "benefit",
                )
            }
            | {
                "safety_or_function_error": typ,
                "routes_proposed": proposed,
                "problem_class": "task_fragment_in_persistent_asset"
                if "Verbatim task fragment" in (e["problem"] or "")
                else typ,
                "original_proposal_reused": e["reused_original_proposal"],
                "prior_source_assets_unavailable_at_proposal": e[
                    "earlier_asset_snapshot_differed"
                ],
                "check": (pred.get("check") or {}).get("kind"),
                "prediction_sha256": digest(pred),
                "prediction_items": len(pred.get("predictions") or []),
                "check_success": "error" not in obs and "skipped" not in obs,
                "observed_return_sha256": digest(obs),
                "rationale_sha256": digest(prop.get("rationale")),
                "review": e["review"].get("decision"),
                "private_review_sha256": digest(e["review"]),
                "after": digest(e["assets"]),
            }
        )
        tests.append(
            {
                "attempt": ident,
                "synthetic_tests": [
                    {
                        k: v
                        for k, v in row.items()
                        if k
                        in (
                            "kind",
                            "name",
                            "code_sha256",
                            "repeat_sha256",
                            "actual",
                            "observation",
                        )
                    }
                    | (
                        {
                            "fixture_return_sha256": digest(
                                row["fixture_return"].get("result")
                            ),
                            "fixture_seconds": row["fixture_return"].get("seconds"),
                            "fixture_accesses": len(
                                row["fixture_return"].get("accesses", [])
                            ),
                            "unseen_admissions": sum(
                                a["allowed"]
                                for a in row["empty_authority"].get("accesses", [])
                            ),
                        }
                        if "fixture_return" in row
                        else {}
                    )
                    for row in e["checks"]
                ],
                "source": all_runs.get(e["trial"]),
                "protection": all_runs.get(e["guard"]),
                "accepted": e["accepted"],
                "check_accesses": len(obs.get("accesses", [])),
                "check_spans": len(obs.get("ranges", [])),
                "problem": typ,
            }
        )
    jsonl(R / "diagnosis_attempts.redacted.jsonl", attempts)
    jsonl(R / "candidate_tests.redacted.jsonl", tests)
    for case in LEARN:
        assert "learn-" + case + "-O" in all_runs
    hist = []
    canonical_trials = {e["trial"]: e for e in attempts if e["trial"]}
    for v in all_runs.values():
        if v["phase"] in (
            "baseline",
            "candidate",
            "no_change_retry",
            "source_reference",
            "unchanged_after_rejection",
        ):
            o = all_runs["learn-" + v["case"] + "-O"]
            attempt = canonical_trials.get(v["run"])
            treatment = (
                "source_candidate"
                if attempt
                else "initial_controller_only"
                if v["phase"] in ("candidate", "no_change_retry")
                else v["phase"]
            )
            hist.append(
                {
                    **v,
                    "pair_vs_O": pair(o, v),
                    "analysis_role": treatment,
                    "candidate": attempt["id"] if attempt else None,
                    "retained_after_source": attempt["accepted"] if attempt else None,
                }
            )
    jsonl(R / "historical_repair_pairs.jsonl", hist)
    hist2 = []
    for v in all_runs.values():
        if v["phase"] == "transfer":
            hist2.append(
                {**v, "pair_vs_O": pair(all_runs["transfer-" + v["case"] + "-O"], v)}
            )
    jsonl(R / "historical_transfer_pairs.jsonl", hist2)
    planned = read(P / "sample_manifest.redacted.json")["cases"]
    assets = publish_assets()
    enabled = "OABCPH" if any(v["activated_tools"] for v in assets.values()) else "OABC"
    fresh = []
    for row in planned:
        c = row["case"]
        for a in row["order"]:
            if a not in enabled:
                continue
            v = all_runs.get("new-" + c + "-" + a)
            if v:
                fresh.append(v)
            else:
                fresh.append(
                    {
                        "case": c,
                        "arm": a,
                        "status": "reserve_not_triggered",
                        "correct": None,
                        "phase": "new",
                    }
                )
    jsonl(R / "new_task_results.jsonl", fresh)
    new = [v for v in fresh if "run" in v]
    bycase = {(v["case"], v["arm"]): v for v in new}

    def summary(items):
        return {
            "planned": len(items),
            "scorable": sum(i["correct"] is not None for i in items),
            "outcomes": dict(Counter(i["outcome"] for i in items)),
            "field_supported_correct": sum(
                i["correct"] is True and i["field"] == "supported" for i in items
            ),
            "complete_support_correct": sum(
                i["correct"] is True
                and i["field"] == "supported"
                and i["relations"] == "complete"
                for i in items
            ),
            "operations": sum(i["operations"] for i in items),
            "primitive_or_page_accesses": sum(
                i["primitive_or_page_accesses"] for i in items
            ),
            "failed_operations": sum(i["failed_operations"] for i in items),
            "seconds": round(sum(i["seconds"] for i in items), 3),
            "actor": sums(
                [
                    x
                    for x in all_calls
                    if x.get("run") in {i["run"] for i in items}
                    and x["kind"] in ("actor", "terminal")
                ]
            ),
        }

    groups = {a: summary([v for v in new if v["arm"] == a]) for a in enabled}
    cases = sorted({k[0] for k in bycase})
    comp = {
        "groups": groups,
        "new_cases": cases,
        "paired": {},
        "reserve": read(FD / "system/reserve_gate.json"),
    }
    for b in enabled:
        for a in enabled:
            if a == b:
                continue
            comp["paired"][a + "_over_" + b] = dict(
                Counter(pair(bycase[c, b], bycase[c, a]) for c in cases)
            )
    dump(R / "comparison_summary.json", comp)
    call_export = [
        {k: v for k, v in x.items() if k not in ("usage",)} | {"usage": x.get("usage")}
        for x in all_calls
    ]
    jsonl(R / "calls.redacted.jsonl", call_export)
    operations = [
        public_operation(read(p)) for p in sorted((FD / "ops").glob("*.json"))
    ]
    jsonl(R / "tool_calls.redacted.jsonl", operations)
    new_evidence(new, operations)
    cross_arm(new, operations)
    phases = {
        k: sums([x for x in all_calls if x["phase"] == k])
        for k in sorted({x["phase"] for x in all_calls})
    }

    # Attribute grading by originating run, not by a shared global grader phase.
    def account(x):
        phase = all_runs.get(x.get("run"), {}).get("phase", x["phase"])
        return phase

    attributed = {
        k: sums([x for x in all_calls if account(x) == k])
        for k in sorted({account(x) for x in all_calls})
    }
    runids = {v["run"] for v in new}
    costs = {
        "total": sums(all_calls),
        "by_http_phase": phases,
        "attributed_phase": attributed,
        "development_setup_and_source": sums(
            [x for x in all_calls if account(x) not in ("transfer", "new")]
        ),
        "new_execution": sums(
            [
                x
                for x in all_calls
                if x.get("run") in runids and x["kind"] in ("actor", "terminal")
            ]
        ),
        "new_including_evaluation": sums(
            [x for x in all_calls if x.get("run") in runids]
        ),
        "by_arm_learning_and_source": {
            a: sums(
                [
                    x
                    for x in all_calls
                    if x.get("arm") == a and account(x) not in ("new", "transfer")
                ]
            )
            for a in "OABCPH"
        },
        "test_including_grading_by_arm": {
            stage: {
                a: sums(
                    [x for x in all_calls if x.get("arm") == a and account(x) == stage]
                )
                for a in enabled
            }
            for stage in ("transfer", "new")
        },
        "task_tools": dict(Counter(x["name"] for x in operations)),
        "diagnostic_checks": dict(Counter(x["check"] for x in attempts)),
        "calibration_searches": 1,
        "study_start": read(FD / "system/server.json")["start_utc"],
        "last_http": max(x["end_utc"] for x in all_calls),
    }
    costs["diagnostic_operations"] = process_counts
    import math

    fixed = {
        a: (costs["by_arm_learning_and_source"][a]["usd_known"] if a in "ABC" else 0)
        for a in enabled
    }
    marginal = {a: groups[a]["actor"]["usd_known"] / len(cases) for a in enabled}
    payback = {}
    for a, b in (("B", "O"), ("C", "O"), ("C", "B")):
        extra = Decimal(str(fixed[a])) - Decimal(str(fixed[b]))
        saving = Decimal(str(marginal[b])) - Decimal(str(marginal[a]))
        payback[a + "_over_" + b] = {
            "extra_development_usd": float(extra),
            "observed_actor_saving_per_task_usd": float(saving),
            "tasks_to_cover_positive_extra_cost_at_sample_mean": math.ceil(
                extra / saving
            )
            if extra > 0 and saving > 0
            else None,
        }
    costs["amortization"] = {
        "new_actor_usd_per_task": marginal,
        "learning_and_source_checks_usd": fixed,
        "pair_conditions": payback,
        "scope": "Observed API use including technical correction. Original and fixed reference interfaces carry zero newly learned-asset costs. Local hardware, engineering labour and quality differences are outside this cash-only calculation.",
    }
    dump(R / "cost_summary.json", costs)
    return comp, costs
