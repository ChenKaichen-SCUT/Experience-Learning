"""Public hash verification is usable on a clean checkout with only the Python standard library."""

import argparse
import hashlib
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "reports/fd6/manifest.json"


def paths():
    paths = [
        ROOT / ".gitignore",
        ROOT / "README.md",
        ROOT / "project_state.json",
        ROOT / "docs/FINDER_FD6_FAILURE_DRIVEN_CAPABILITY_DIAGNOSIS_GUIDE.md",
    ]
    for root in ("protocol/fd6", "reports/fd6", "assets/fd6", "patches/fd6"):
        paths.extend(
            x
            for x in (ROOT / root).rglob("*")
            if x.is_file() and "__pycache__" not in x.parts
        )
    for folder, pat in (("scripts", "fd6*.py"), ("tests", "test_fd6*.py")):
        paths.extend((ROOT / folder).glob(pat))
    return sorted(p for p in set(paths) if p != P)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def manifest():
    files = {p.relative_to(ROOT).as_posix(): digest(p.read_bytes()) for p in paths()}
    return {
        "algorithm": "SHA256",
        "files": files,
        "file_set_sha256": digest(
            json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
        ),
    }


def verify():
    stored = json.loads(P.read_bytes())
    if manifest() != stored:
        raise ValueError("Public release hashes differ")
    report = P.parent
    read = lambda p: json.loads((report / p).read_bytes())
    lines = lambda p: [
        json.loads(s) for s in (report / p).read_bytes().splitlines() if s
    ]
    summary = read("cost_summary.json")
    calls = lines("calls.redacted.jsonl")
    ops = lines("tool_calls.redacted.jsonl")
    assert len({c["id"] for c in calls}) == len(calls) == summary["total"]["http"]
    assert (
        len({o["id"] for o in ops}) == len(ops) == sum(summary["task_tools"].values())
    )
    for currency in ("usd", "cny"):
        total = sum(Decimal(str(c.get("cost_" + currency) or 0)) for c in calls)
        assert total == Decimal(str(summary["total"][currency + "_known"]))
    for public_name, usage_key in (
        ("input", "prompt_tokens"),
        ("output", "completion_tokens"),
        ("cache_hit", "prompt_cache_hit_tokens"),
        ("cache_miss", "prompt_cache_miss_tokens"),
    ):
        assert (
            sum((c["usage"] or {}).get(usage_key, 0) for c in calls)
            == summary["total"][public_name]
        )
    freeze = json.loads((ROOT / "protocol/fd6/asset_freeze.json").read_bytes())
    for arm, asset in read("asset_manifest.json").items():
        assert freeze["arm_sha256"][arm] == asset["sha256"]
        for name, expected_hash in asset["files"].items():
            assert stored["files"][name] == expected_hash
    rows = lines("new_task_results.jsonl")
    comp = read("comparison_summary.json")
    tested = {(r["case"], r["arm"]): r for r in rows if "run" in r}
    assert len(tested) == len(comp["new_cases"]) * len(comp["groups"])
    for a, g in comp["groups"].items():
        current = [r for r in rows if r["arm"] == a and "run" in r]
        assert (
            len(current) == g["planned"]
            and sum(r["correct"] is not None for r in current) == g["scorable"]
        )
        assert sum(r["operations"] for r in current) == g["operations"]
        assert Counter(r["outcome"] for r in current) == g["outcomes"]
    for key, published in comp["paired"].items():
        treatment, baseline = key.split("_over_")
        outcomes = []
        for case in comp["new_cases"]:
            prev, nxt = tested[case, baseline], tested[case, treatment]
            if prev["correct"] is None or nxt["correct"] is None:
                result = "unknown"
            elif prev["correct"] == nxt["correct"]:
                result = "both_correct" if nxt["correct"] else "both_failed"
            elif prev["correct"]:
                result = "regressed"
            elif nxt["field"] == "supported":
                result = "rescued_field_supported"
            else:
                result = "corrected_without_verified_field"
            outcomes.append(result)
        assert Counter(outcomes) == published
    return len(stored["files"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["write", "verify"])
    args = ap.parse_args()
    if args.action == "write":
        P.write_text(
            json.dumps(manifest(), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf8",
            newline="\n",
        )
    print("Verified public files:", verify())
