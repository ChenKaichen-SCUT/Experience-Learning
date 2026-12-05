"""Verify public FD9 files in a clean clone with the Python standard library."""

import argparse
import hashlib
import json
import subprocess
from collections import Counter
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "protocol/fd9"
R = ROOT / "reports/fd9"
A = ROOT / "assets/fd9"
BASE = "2aab5e56aad9312dd8f8a16158c991c02db4695a"


def get(p):
    return json.loads(p.read_bytes())


def h(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def lines(name):
    return [json.loads(s) for s in (R / name).read_bytes().splitlines() if s.strip()]


def save(p, v):
    p.write_bytes(
        (json.dumps(v, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    )


def files():
    paths = [
        ROOT / "project_state.json",
        ROOT / "scripts/.gitattributes",
        ROOT / "docs/FINDER_FD9_EXPERIENCE_LEARNABILITY_GUIDE.md",
        *ROOT.glob("scripts/fd9*.py"),
        *ROOT.glob("tests/test_fd9*.py"),
    ]
    for folder in (P, A, R):
        paths.extend(
            f for f in folder.rglob("*") if f.is_file() and f != R / "manifest.json"
        )
    return {f.relative_to(ROOT).as_posix(): h(f) for f in sorted(paths)}


def measures():
    for name in (
        "summary.md",
        "source_results.jsonl",
        "source_pair_inventory.jsonl",
        "source_behavior_counts.csv",
        "source_cases.md",
        "reflections.redacted.jsonl",
        "curator_edits.redacted.jsonl",
        "learned_experience.md",
        "experience_provenance.jsonl",
        "new_task_results.jsonl",
        "paired_results.jsonl",
        "comparison_summary.json",
        "new_behavior_evidence.redacted.jsonl",
        "qualitative_cases.md",
        "next_direction.md",
        "calls.redacted.jsonl",
        "tool_calls.redacted.jsonl",
        "cost_summary.json",
        "runtime_metrics.json",
        "engineering_checks.json",
        "README.md",
    ):
        assert (R / name).is_file(), name
    plan = get(P / "plan.json")
    assert (
        plan["base"] == BASE
        and plan["shared_api"] == 4
        and plan["retrievers"] == plan["batch"] == 1
        and plan["operations"] == plan["decisions"] == 50
    )
    for folder, items in [(P, plan["inputs"]), (ROOT / "scripts", plan["code"])]:
        for n, d in items.items():
            assert h(folder / n) == d, n
    assert (
        get(P / "sources.lock.json")["manual_sha256"]
        == get(P / "config.redacted.json")["F_sha256"]
    )
    m = get(P / "sample_manifest.redacted.json")
    C = m["cases"]
    assert (
        len(C)
        == len({r["qid_sha256"] for r in C})
        == len({r["case"] for r in C})
        == 30 + m["validation_planned"]
    )
    assert not {r["qid_sha256"] for r in C}.intersection(
        get(P / "exposure_audit.json")["excluded_sha256"]
    )
    labels = {r["case"]: r for r in C}
    arms = ("N", "K", "F", "L")
    gate = get(P / "source_reserve_gate.json")
    src = lines("source_results.jsonl")
    new = lines("new_task_results.jsonl")
    assert len(src) == 90 and len(new) == 4 * m["validation_planned"]
    assert len({r["run"] for r in src + new}) == len(src) + len(new)
    assert all(
        r["arm"] == "K"
        and r["rep"] in labels[r["case"]]["order"]
        and labels[r["case"]]["split"] == "learn"
        for r in src
    )
    assert all(
        r["started"]
        and r["arm"] in labels[r["case"]]["order"]
        and labels[r["case"]]["split"] == "validation"
        for r in new
    )
    active = [r for r in (src + new) if r["started"]]
    assert len(active) == 72 + 18 * gate["open"] + len(new)
    inv = lines("source_pair_inventory.jsonl")
    core = [r for r in inv if r["cohort"] == "source-core"]
    wrong = sum(r["wrong"] > 0 for r in core)
    mix = sum(r["wrong"] > 0 and r["supported_correct"] > 0 for r in core)
    assert (
        wrong == gate["distinct_wrong"]
        and mix == gate["distinct_mixed_supported"]
        and gate["open"] == (wrong < 8 or mix < 6)
    )
    freeze = get(P / "asset_freeze.json")
    assert (
        h(A / "L.md") == freeze["learned_sha256"]
        and h(P / "source_seal.json") == freeze["source_seal_sha256"]
    )
    for f, d in freeze["asset_files"].items():
        assert h(ROOT / f) == d
    starts = [r["start_utc"] for r in new]
    assert (
        max(r["end_utc"] for r in src if r["started"])
        <= get(P / "source_seal.json")["utc"]
        <= freeze["utc"]
        <= min(starts)
    )
    menu = get(P / "config.redacted.json")["schema_sha256"]
    for r in active:
        assert (
            r["schemas_sha256"] == menu
            and r["system_sha256"] == freeze["arms"][r["arm"]]["system_sha256"]
        )
        assert (
            r["operations"] == r["search"] + r["read"] + r["other_operations"] <= 50
            and r["turns"] <= 50
        )
        assert r["method"] == "technical_unknown" or r["correct"] is not None
        if r["supported_correct"]:
            assert r["correct"] is True and any(
                w["role"] == "field" for w in r["witnesses"]
            )
        if r["complete_correct"]:
            assert r["supported_correct"] and any(
                w["role"] == "relation" for w in r["witnesses"]
            )
    ops = lines("tool_calls.redacted.jsonl")
    assert (
        len(ops) == len({r["id"] for r in ops}) == sum(r["operations"] for r in active)
    )
    assert all(
        r["seen_at_turn_start"] for r in ops if r["name"] == "read_document" and r["ok"]
    )
    refs = lines("reflections.redacted.jsonl")
    pairs = get(P / "source_seal.json")["pairs"]
    assert len(refs) == len(pairs) * 2
    srcids = {r["id"] for r in refs if r["admitted"] and r["grounded_both_sides"]}
    assert all(
        set(b["reflection_ids"]) <= srcids
        and b["source_cases"]
        and all(c.startswith("S") for c in b["source_cases"])
        for b in lines("experience_provenance.jsonl")
    )
    comp = get(R / "comparison_summary.json")
    by = {(r["case"], r["arm"]): r for r in new}
    ps = lines("paired_results.jsonl")
    assert len(ps) == 5 * m["validation_planned"]
    for a in arms:
        rs = [r for r in new if r["arm"] == a]
        g = comp["groups"][a]
        assert (
            len(rs) == g["planned"]
            and sum(r["correct"] is True for r in rs) == g["correct"]
            and g["wrong"] + g["correct"] == g["scorable"]
        )
    for k, p in comp["paired"].items():
        a, b = k.split("-")
        rr = [r for r in ps if (r["left"], r["right"]) == (a, b)]
        assert len(rr) == len({r["case"] for r in rr}) == m["validation_planned"]
        for r in rr:
            x = by[r["case"], a]["correct"]
            y = by[r["case"], b]["correct"]
            assert r["outcome"] == (
                "unknown"
                if x is None or y is None
                else "both_correct"
                if x and y
                else "both_wrong"
                if not x and not y
                else "rescued"
                if x
                else "regressed"
            )
        n = Counter(r["outcome"] for r in rr)
        assert all(
            p[j] == n[j]
            for j in ("unknown", "both_wrong", "both_correct", "rescued", "regressed")
        )
        if p["paired_scorable"]:
            assert (
                p["conservative_paired_95"][0]
                <= p["net"]
                <= p["conservative_paired_95"][1]
            )
    calls = lines("calls.redacted.jsonl")
    fin = get(R / "cost_summary.json")
    total = fin["total"]
    assert (
        not fin["unsettled_ids"]
        and len(calls) == len({r["id"] for r in calls}) == total["requests"]
    )
    for i in (0, 1):
        assert sum(
            Decimal(str(r.get("cost_interval_usd", [0, 0])[i])) for r in calls
        ) == Decimal(str(total["usd_interval"][i]))
    assert (
        sum(r.get("usage", {}).get("total_tokens", 0) for r in calls)
        == total["usage"]["total_tokens"]
    )
    rt = get(R / "runtime_metrics.json")
    assert (
        0 < rt["model_peak"] <= 4
        and rt["search_peak"] == 1
        and rt["max_overlapping_grader_requests"] <= 2
    )
    assert get(R / "engineering_checks.json")["validated_tool_receipts"] == len(ops)
    return {
        "source_runs": sum(r["started"] for r in src),
        "validation_runs": len(new),
        "provider_requests": len(calls),
        "usd_interval": total["usd_interval"],
        "unknown_validation": sum(r["correct"] is None for r in new),
        "source_reserve_open": gate["open"],
    }


def seal():
    m = measures()
    prior = json.loads(
        subprocess.check_output(["git", "show", BASE + ":project_state.json"], cwd=ROOT)
    )
    save(
        ROOT / "project_state.json",
        {
            "completed_stage": "FD9",
            "fd9": {
                **m,
                "base": BASE,
                "manifest": "reports/fd9/manifest.json",
                "report": "reports/fd9/summary.md",
            },
            "previous_stage": prior,
            "next_stage": None,
            "next_stage_authorized": False,
        },
    )
    save(R / "manifest.json", {"algorithm": "SHA256", "base": BASE, "files": files()})
    return verify()


def verify():
    m = measures()
    manifest = get(R / "manifest.json")
    assert manifest["files"] == files() and manifest["base"] == BASE
    state = get(ROOT / "project_state.json")
    assert (
        state["completed_stage"] == "FD9"
        and not state["next_stage_authorized"]
        and state["previous_stage"]["completed_stage"] == "FD8"
    )
    print("Verified FD9", len(manifest["files"]), "public files", m)
    return m


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("verify", "seal"), default="verify", nargs="?"
    )
    (verify if parser.parse_args().action == "verify" else seal)()
