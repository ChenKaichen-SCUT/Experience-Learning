"""Public-only integrity checks and manifest for the sealed FD8 release (standard library)."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "protocol/fd8"
R = ROOT / "reports/fd8"
BASE = "9bbf19ef257aeae3743d6ccd3c426b8c0199e2b9"


def read(p):
    return json.loads(p.read_bytes())


def lines(n):
    return [json.loads(s) for s in (R / n).read_bytes().splitlines() if s.strip()]


def h(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, v):
    path.write_text(
        json.dumps(v, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf8",
        newline="\n",
    )


def existing():
    files = [
        ROOT / "project_state.json",
        ROOT / "docs/FINDER_FD8_TOOL_GENERALIZATION_ANALYSIS_GUIDE.md",
        *ROOT.glob("scripts/fd8*.py"),
        *ROOT.glob("tests/test_fd8*.py"),
    ]
    files.extend(
        p
        for folder in (P, R)
        for p in folder.rglob("*")
        if p.is_file() and p.name != "manifest.json"
    )
    return {p.relative_to(ROOT).as_posix(): h(p) for p in sorted(files)}


def measures():
    required_reports = [
        "summary.md",
        "README.md",
        "qualitative_cases.md",
        "next_direction.md",
        "f03_trace.md",
        "historical_inventory.csv",
        "witness_inventory.redacted.jsonl",
        "offline_replay.jsonl",
        "offline_calls.redacted.jsonl",
        "offline_pairs.csv",
        "offline_summary.json",
        "failure_breakdown.csv",
        "local_pairs.jsonl",
        "local_decisions.redacted.jsonl",
        "local_evidence.jsonl",
        "failure_attribution.jsonl",
        "bundle_sensitivity.jsonl",
        "new_task_results.jsonl",
        "new_task_evidence.jsonl",
        "new_pairs.jsonl",
        "comparison_summary.json",
        "new_cross_arm_visibility.jsonl",
        "tool_usage.csv",
        "primary_seal.json",
        "calls.redacted.jsonl",
        "tool_calls.redacted.jsonl",
        "cost_summary.json",
        "runtime_metrics.json",
        "engineering_preflight.json",
        "engineering_checks.json",
        "natural_evidence_audit.json",
    ]
    assert all((R / name).is_file() for name in required_reports)
    assert not read(R / "natural_evidence_audit.json")["source_content_disagreements"]
    q = read(P / "new_queue.json")
    assert len(q["cases"]) == 12
    assert len({v["qid_sha256"] for v in q["cases"]}) == 12
    assert not set(q["exclusions"]) & {v["qid_sha256"] for v in q["cases"]}
    plan = read(P / "plan.json")
    assert all(h(P / n) == v for n, v in plan["inputs"].items())
    for a, v in read(P / "assets.lock.json").items():
        for k, d in v.get("files", v.get("source", {})).items():
            assert h(ROOT / k) == d
    assert (
        plan["global_API"] == 4
        and plan["search_batch"] == 1
        and plan["fresh_operations"] == 50
    )
    o = read(R / "offline_summary.json")
    assert len(lines("offline_calls.redacted.jsonl")) == o["native_calls"]
    assert all(h(R / k) == v for k, v in read(R / "offline_seal.json").items())
    w = lines("witness_inventory.redacted.jsonl")
    assert (
        len(w) == o["original_docs_reviewed"]
        and sum(r["included"] for r in w) == o["instances"]
    )
    assert len({r["case"] for r in w}) == o["questions"]
    content_audit = read(R / "source_content_audit.json")
    assert (
        content_audit["return_hashes_checked"] == o["native_calls"]
        and not content_audit["disagreements"]
    )
    assert len(lines("offline_replay.jsonl")) == o["original_replayed"]
    f03 = [
        r
        for r in lines("offline_replay.jsonl")
        if r["case"] == "F03" and r["arm"] == "G-B"
    ]
    assert len(f03) == 6 and all(
        r["trace"]["intermediate_reconstructs_native"] for r in f03
    )
    local = lines("local_pairs.jsonl")
    assert len(local) == len(read(P / "local_plan.json")["cases"]) * 4
    assert all(
        x["successful_searches"] == 0 and x["operations"] <= 6 and x["decisions"] <= 6
        for x in local
    )
    gate = read(R / "reserve_gate.json")
    assert gate["input_arms"] == ["O"] and len(gate["rows"]) == 8
    assert gate["open"] == (
        sum(x["correct"] is False for x in gate["rows"]) <= 1
        or sum(x["status"] == "hidden" for x in gate["rows"]) < 2
    )
    nr = lines("new_task_results.jsonl")
    assert len(nr) == 60 and len({(x["case"], x["arm"]) for x in nr}) == 60
    active = [x for x in nr if x["started"]]
    assert len(active) == 40 + 20 * gate["open"]
    assert all(r["operations"] <= 50 and r["decisions"] <= 50 for r in active)
    result_by_run = {r["run"]: r for r in active}
    rescue_rows = lines("reading_rescue_review.jsonl")
    rescues = {r["run"] for r in rescue_rows if r["confirmed"]}
    for r in rescue_rows:
        own, original = result_by_run[r["run"]], result_by_run[r["O_run"]]
        assert own["case"] == original["case"] == r["case"] and original["arm"] == "O"
        assert (
            own["correct"] is True
            and original["correct"] is False
            and r["read_witnesses"]
        )
        d = r["details"]
        assert r["confirmed"] == (
            own["field"] == "supported"
            and d["same_source_missing_before_read"] is True
            and d["O_missing_equivalent_evidence"] is True
        )
    assert {
        r["run"] for r in lines("new_task_evidence.jsonl") if r["strict_reading_rescue"]
    } == rescues
    comp = read(R / "comparison_summary.json")
    assert comp["primary_first_attempts"] == len(active)
    for a, g in comp["groups"].items():
        rr = [x for x in active if x["arm"] == a]
        assert len(rr) == g["started"]
        assert sum(x["run"] in rescues for x in rr) == g["strict_read_rescues"]
        assert (
            sum(x["correct"] is True for x in rr) == g["correct"]
            and sum(x["correct"] is None for x in rr) == g["unknown"]
        )
    pairs = lines("new_pairs.jsonl")
    assert len(pairs) == len(active) // 5 * 10
    for k, t in comp["paired"].items():
        a, b = k.split("/")
        rr = [r for r in pairs if r["left"] == a and r["right"] == b]
        assert all(
            t[n] == sum(x["outcome"] == n for x in rr)
            for n in ("rescued", "regressed", "both_correct", "both_wrong", "unknown")
        )
        if t["scorable_pairs"]:
            lo, hi = t["paired_difference_conservative_95"]
            assert lo <= t["paired_difference"] <= hi
    costs = read(R / "cost_summary.json")
    calls = lines("calls.redacted.jsonl")
    assert len(calls) == len({r["id"] for r in calls}) == costs["total"]["requests"]
    assert (
        sum(r.get("usage", {}).get("total_tokens", 0) for r in calls)
        == costs["total"]["usage"]["total_tokens"]
    )
    from decimal import Decimal

    for i in (0, 1):
        assert sum(
            Decimal(str(r.get("cost_interval_usd", [0, 0])[i])) for r in calls
        ) == Decimal(str(costs["total"]["usd_interval"][i]))
    assert (
        read(R / "runtime_metrics.json")["model_peak"] <= 4
        and read(R / "runtime_metrics.json")["search_peak"] == 1
    )
    ops = lines("tool_calls.redacted.jsonl")
    assert (
        len(ops)
        == len({x["id"] for x in ops})
        == read(R / "engineering_checks.json")["validated_tool_receipts"]
    )
    return len(calls), len(active), len(local)


def seal():
    n, new, local = measures()
    old = json.loads(
        subprocess.check_output(["git", "show", BASE + ":project_state.json"], cwd=ROOT)
    )
    state = {
        "completed_stage": "FD8",
        "fd8": {
            "historical_questions": read(R / "offline_summary.json")["questions"],
            "core_questions": 8,
            "reserve_activated": read(R / "reserve_gate.json")["open"],
            "new_first_attempts": new,
            "local_trajectories": local,
            "bundle_trajectories": read(R / "comparison_summary.json")[
                "bundle_trajectories"
            ],
            "paid_requests": n,
            "actual_cost_usd_interval": read(R / "cost_summary.json")["total"][
                "usd_interval"
            ],
            "not_started": [
                [r["case"], r["arm"]]
                for r in lines("new_task_results.jsonl")
                if not r["started"]
            ],
            "unknown_first_answers": [
                r["run"]
                for r in lines("new_task_results.jsonl")
                if r["started"] and r["correct"] is None
            ],
            "manifest": "reports/fd8/manifest.json",
            "report": "reports/fd8/summary.md",
            "base": BASE,
        },
        "next_stage": None,
        "next_stage_authorized": False,
        "previous_stage": old,
    }
    save(ROOT / "project_state.json", state)
    files = existing()
    save(R / "manifest.json", {"algorithm": "SHA256", "base": BASE, "files": files})
    return verify()


def verify():
    measured = measures()
    assert read(R / "manifest.json")["files"] == existing()
    state = read(ROOT / "project_state.json")
    assert state["completed_stage"] == "FD8" and not state["next_stage_authorized"]
    print(
        "Verified FD8:",
        len(existing()),
        "public files,",
        *measured,
        "(provider requests, fresh runs, main local runs).",
    )
    return measured


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("seal", "verify"), default="verify", nargs="?")
    (seal if p.parse_args().action == "seal" else verify)()
