"""Publish or verify the documented source milestone independently of validation."""

import argparse
import hashlib
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "protocol/fd9"
R = ROOT / "reports/fd9"
CP = R / "checkpoints/source90"
CUT = "reflect-S21-r1"


def get(p):
    return json.loads(p.read_bytes())


def rows(p):
    return [json.loads(x) for x in p.read_bytes().splitlines() if x.strip()]


def h(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build():
    from common import jsonl
    from fd9_audit import engineering
    from fd9_citations import audit
    from fd9_common import FD, digest, ledger_rows, lock, manifest, read, source_seal
    from fd9_learn import instance_risk
    from fd9_metrics import finance, tool_metrics
    from fd9_source_analysis import main as source_report

    if (CP / "milestone.json").is_file():
        return
    event = next(
        read(f)
        for f in sorted((FD / "system/admission-events").glob("*-" + CUT + ".json"))
        if read(f)["reason"] == "single_unavailable"
    )
    cut = event["utc"]
    records = [r for r in ledger_rows() if r.get("end_utc", "9999") <= cut]
    assert len(records) == 1658 and all(r["status"] == "ok" for r in records)
    assert not any(r["id"] == CUT or r.get("phase") == "validation" for r in records)
    CP.mkdir(exist_ok=True, parents=True)
    if not (R / "source_results.jsonl").is_file():
        source_report()
    runs = [read(p) for p in sorted((FD / "runs").glob("S*.json"))]
    assert len(runs) == 90 and max(r["end_utc"] for r in runs) < cut
    finance(records, destination=CP)
    _, ops, _ = tool_metrics(runs, records, destination=CP)
    engineering(runs, records, ops, only_source=True, destination=CP)
    audit(destination=CP)
    briefs = []
    ids = {r["id"] for r in records}
    for kind in ("compare", "reflect"):
        for pair in source_seal()["pairs"]:
            name = kind + "-" + pair["id"]
            if name not in ids:
                briefs.append(
                    {
                        "id": name,
                        "kind": kind,
                        "case": pair["case"],
                        "success": pair["success"],
                        "failure": pair["failure"],
                        "status": "not_sent",
                        "reason": "single_request_funding_guard",
                    }
                )
                continue
            v = read(FD / "learning" / (name + ".json"))
            raw = v["raw"]
            item = {
                "id": name,
                "kind": kind,
                "case": v["case"],
                "success": pair["success"],
                "failure": pair["failure"],
                "status": "received",
                "input_sha256": v["input_sha256"],
                "output_sha256": digest(raw),
                "evidence": v["verified_witnesses"],
                "admitted_by_frozen_reflection_check": v["admit"],
                "published_to_actor": False,
            }
            if kind == "reflect":
                quote = (
                    raw["action"]
                    .split(";")[0]
                    .split(" (for example")[0]
                    .split(", for example")[0]
                )
                assert quote in raw["action"] and not instance_risk(quote)
                item.update(
                    {
                        "stage": raw["stage"],
                        "action_excerpt_verbatim": quote,
                        "raw_action_sha256": digest(raw["action"]),
                        "verification": "source_observations_only",
                    }
                )
            briefs.append(item)
    jsonl(CP / "learning_receipts.redacted.jsonl", briefs)
    targets = [
        {
            "case": v["case"],
            "arm": a,
            "status": "not_started",
            "started": False,
            "score": None,
            "reason": "final_learned_asset_not_yet_frozen",
        }
        for v in manifest()["cases"]
        if v["cohort"] == "validation"
        for a in v["order"]
    ]
    jsonl(CP / "validation_slots.jsonl", targets)
    hand = read(P / "source_reserve_gate.json")
    g = rows(R / "source_results.jsonl")
    return lock(
        CP / "milestone.json",
        {
            "milestone": "FD9 source collection and scoring complete; last source reflection awaiting payment capacity",
            "as_of_utc": cut,
            "source_runs": len(runs),
            "official_source_questions": 30,
            "reserve_triggered": hand["open"],
            "source_correct": sum(r["correct"] is True for r in g),
            "source_wrong": sum(r["correct"] is False for r in g),
            "source_unknown": sum(r["correct"] is None for r in g),
            "eligible_source_pairs": len(source_seal()["pairs"]),
            "open_reviews_received": sum(
                x["kind"] == "compare" and x["status"] == "received" for x in briefs
            ),
            "reflections_received": sum(
                x["kind"] == "reflect" and x["status"] == "received" for x in briefs
            ),
            "curator_requests": sum(r["kind"] == "curate" for r in records),
            "learned_asset_frozen_at_checkpoint": False,
            "validation_first_attempts": 0,
            "validation_planned_slots": len(targets),
            "paid_records": len(records),
            "outstanding_or_unsettled": 0,
            "blocked_request": CUT,
            "request_sent": False,
            "charged_for_blocked_request": False,
            "required_worst_case_reservation": {"USD": 0.7742274, "CNY": 5.161516},
            "new_questions_or_answers_delivered_to_learning_roles": 0,
            "validation_gold_released_at_checkpoint": 0,
            "causal_or_generalization_result_available": False,
            "reservation_evidence_sha256": digest(event),
            "source_seal_sha256": h(P / "source_seal.json"),
            "study_complete": False,
        },
    )


def material():
    base = [
        ROOT / "docs/FINDER_FD9_EXPERIENCE_LEARNABILITY_GUIDE.md",
        ROOT / "scripts/.gitattributes",
        ROOT / "assets/fd9/K.md",
    ]
    base.extend(
        ROOT / "scripts" / n
        for n in (
            *get(P / "plan.json")["code"],
            "fd9_admission.py",
            "fd9_checkpoint.py",
        )
    )
    base.extend(ROOT / "tests" / n for n in ("test_fd9.py", "test_fd9_admission.py"))
    base.extend(
        p for p in P.rglob("*") if p.is_file() and p.name not in ("asset_freeze.json",)
    )
    base.extend(
        R / n
        for n in (
            "source_results.jsonl",
            "source_pair_inventory.jsonl",
            "source_contrasts.redacted.jsonl",
            "source_trajectory_profiles.jsonl",
            "source_cases.md",
            "source_behavior_counts.csv",
            "source_opportunity_coding.json",
        )
    )
    base.extend(p for p in CP.rglob("*") if p.is_file() and p.name != "manifest.json")
    return {p.relative_to(ROOT).as_posix(): h(p) for p in sorted(base)}


def seal():
    from fd9_common import lock

    lock(
        CP / "manifest.json",
        {
            "algorithm": "SHA256",
            "scope": "source90 checkpoint; subsequent files and full study are separately versioned",
            "files": material(),
        },
    )
    return verify()


def verify():
    m = get(CP / "manifest.json")
    for n, d in m["files"].items():
        assert h(ROOT / n) == d, n
    plan = get(P / "plan.json")
    for directory, items in [(P, plan["inputs"]), (ROOT / "scripts", plan["code"])]:
        for n, d in items.items():
            assert h(directory / n) == d, n
    admission = get(P / "admission_recovery.json")
    assert h(ROOT / "scripts/fd9_admission.py") == admission["admission_code_sha256"]
    assert h(P / "plan.json") == admission["original_plan_sha256"]
    assert plan["shared_api"] == 4 and plan["retrievers"] == plan["batch"] == 1
    assert plan["operations"] == plan["decisions"] == 50
    config = get(P / "config.redacted.json")
    assert h(ROOT / "assets/fd9/K.md") == config["K_sha256"]
    selected = get(P / "sample_manifest.redacted.json")
    cohorts = {r["case"]: r for r in selected["cases"]}
    fingerprints = {r["qid_sha256"] for r in cohorts.values()}
    assert len(selected["cases"]) == len(cohorts) == len(fingerprints) == 54
    assert fingerprints.isdisjoint(get(P / "exposure_audit.json")["excluded_sha256"])
    z = get(CP / "milestone.json")
    assert (
        not z["study_complete"]
        and not z["learned_asset_frozen_at_checkpoint"]
        and not z["request_sent"]
    )
    sr = rows(R / "source_results.jsonl")
    inv = rows(R / "source_pair_inventory.jsonl")
    assert (
        len(sr) == len({x["run"] for x in sr}) == 90
        and len(inv) == 30
        and all(x["started"] for x in sr)
    )
    assert {(r["case"], r["rep"]) for r in sr} == {
        (r["case"], attempt)
        for r in cohorts.values()
        if r["split"] == "learn"
        for attempt in r["order"]
    }
    assert all(
        r["arm"] == "K"
        and r["system_sha256"] == config["system_sha256"]["K"]
        and r["schemas_sha256"] == config["schema_sha256"]
        for r in sr
    )
    assert (
        sum(r["correct"] is True for r in sr) == z["source_correct"]
        and sum(r["correct"] is False for r in sr) == z["source_wrong"]
    )
    g = get(P / "source_reserve_gate.json")
    assert g["open"] == (g["distinct_wrong"] < 8 or g["distinct_mixed_supported"] < 6)
    core = [r for r in inv if r["cohort"] == "source-core"]
    assert len(core) == 24 and g["completely_scored_slots"] == 72
    assert sum(r["wrong"] > 0 for r in core) == g["distinct_wrong"]
    assert (
        sum(r["wrong"] > 0 and r["supported_correct"] > 0 for r in core)
        == g["distinct_mixed_supported"]
    )
    proof = get(P / "source_seal.json")
    assert h(P / "source_seal.json") == z["source_seal_sha256"]
    assert len(proof["pairs"]) == z["eligible_source_pairs"]
    calls = rows(CP / "calls.redacted.jsonl")
    financial = get(CP / "cost_summary.json")["total"]
    assert len(calls) == len({r["id"] for r in calls}) == financial["requests"] == z[
        "paid_records"
    ] and all(r["status"] == "ok" for r in calls)
    assert all(r["id"] != z["blocked_request"] for r in calls)
    assert len({r["provider_request_sha256"] for r in calls}) == len(calls)
    for i in (0, 1):
        assert sum(Decimal(str(r["cost_interval_usd"][i])) for r in calls) == Decimal(
            str(financial["usd_interval"][i])
        )
    assert (
        sum(r["usage"]["total_tokens"] for r in calls)
        == financial["usage"]["total_tokens"]
    )
    ops = rows(CP / "tool_calls.redacted.jsonl")
    assert len(ops) == len({r["id"] for r in ops}) == sum(r["operations"] for r in sr)
    calls_by_run = Counter((r["run"], r["name"]) for r in ops)
    for r in sr:
        assert (r["search"], r["read"]) == (
            calls_by_run[r["run"], "search"],
            calls_by_run[r["run"], "read_document"],
        )
    assert all(r["operations"] <= 50 and r["turns"] <= 50 for r in sr)
    assessment = rows(CP / "learning_receipts.redacted.jsonl")
    received = Counter(r["kind"] for r in assessment if r["status"] == "received")
    assert received == {
        "compare": z["open_reviews_received"],
        "reflect": z["reflections_received"],
    }
    assert all(
        not r["published_to_actor"] for r in assessment if r["status"] == "received"
    )
    assert {r["id"] for r in assessment if r["status"] == "received"} == {
        r["id"] for r in calls if r["kind"] in ("compare", "reflect")
    }
    val = rows(CP / "validation_slots.jsonl")
    assert (
        len(val)
        == len({(r["case"], r["arm"]) for r in val})
        == z["validation_planned_slots"]
    )
    assert {(r["case"], r["arm"]) for r in val} == {
        (r["case"], a)
        for r in cohorts.values()
        if r["split"] == "validation"
        for a in r["order"]
    }
    assert all(r["started"] is False and r["score"] is None for r in val)
    print(
        "Verified FD9 source checkpoint",
        len(m["files"]),
        "files,",
        len(sr),
        "source runs,",
        len(calls),
        "paid records,",
        len(val),
        "unstarted validation slots.",
    )
    return len(m["files"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("build", "seal", "verify"), default="verify", nargs="?"
    )
    {"build": build, "seal": seal, "verify": verify}[parser.parse_args().action]()
