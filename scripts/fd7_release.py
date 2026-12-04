"""Verify the FD7 public release on a clean checkout using only the standard library."""

import argparse
import csv
import hashlib
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports/fd7"
MANIFEST = REPORT / "manifest.json"


def paths():
    group = [
        ROOT / ".gitignore",
        ROOT / "README.md",
        ROOT / "project_state.json",
        ROOT / "docs/FINDER_FD7_DIAGNOSIS_REPAIR_ALIGNMENT_GUIDE.md",
    ]
    for folder in ("protocol/fd7", "reports/fd7", "assets/fd7", "patches/fd7"):
        group.extend(
            p
            for p in (ROOT / folder).rglob("*")
            if p.is_file() and "__pycache__" not in p.parts
        )
    group.extend((ROOT / "scripts").glob("fd7*.py"))
    group.extend((ROOT / "tests").glob("test_fd7*.py"))
    return sorted({p for p in group if p != MANIFEST})


def sha(data):
    return hashlib.sha256(data).hexdigest()


def manifest():
    files = {p.relative_to(ROOT).as_posix(): sha(p.read_bytes()) for p in paths()}
    return {
        "algorithm": "SHA256",
        "files": files,
        "file_set_sha256": sha(
            json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
        ),
    }


def jsonfile(n):
    return json.loads((REPORT / n).read_bytes())


def lines(n):
    return [json.loads(line) for line in (REPORT / n).read_bytes().splitlines() if line]


def verify():
    assert manifest() == json.loads(MANIFEST.read_bytes()), "Release bytes differ"
    attempts = lines("diagnosis_attempts.redacted.jsonl")
    with (REPORT / "repair_alignment.csv").open(encoding="utf8", newline="") as f:
        tab = list(csv.DictReader(f))
    keys = ("method", "source", "repeat", "slot")
    assert [tuple(str(r[k]) for k in keys) for r in attempts] == [
        tuple(r[k] for k in keys) for r in tab
    ]
    assert len(set(r["id"] for r in attempts)) == len(tab)
    summary = jsonfile("comparison_summary.json")
    for case in ("F04", "T07"):
        for a in "BDR":
            rr = [x for x in attempts if x["source"] == case and x["method"] == a]
            c = summary["source"][case][a]
            assert len(rr) == c["candidates"]
            assert sum(x["eligible"] and x["slot"] == 1 for x in rr) == c["first_pass"]
            assert len({x["repeat"] for x in rr if x["eligible"]}) == c["ever_pass"]
            assert (
                sum(x["exact_diagnosis_tested_unchanged"] for x in rr)
                == c["exact_but_tested_unchanged"]
            )
    new = lines("new_task_pairs.jsonl")
    assert len(new) == 24 and len({(x["case"], x["arm"]) for x in new}) == 24
    for a, g in summary["new"]["groups"].items():
        tt = [x for x in new if x["arm"] == a]
        assert (
            len(tt) == g["assigned"]
            and sum(x["started"] for x in tt) == g["started"]
            and sum(x["correct"] is True for x in tt) == g["correct"]
        )
    transfer = lines("transfer_pairs.jsonl")
    assert len({(r["case"], r["arm"]) for r in transfer}) == len(transfer) == 24
    assert all(
        r["correct"] is None
        for r in transfer
        if r["execution"] == "fixed_response_stopped"
    )
    assert all(
        row["dispatch"]["batch_complete"]
        for row in transfer
        if row["family"] == "flow" and row["actual"]
    )
    calls = lines("calls.redacted.jsonl")
    cost = jsonfile("cost_summary.json")
    assert len(calls) == len({c["id"] for c in calls}) == cost["total"]["http"]
    for ccy in ("usd", "cny"):
        amount = sum(
            Decimal(str(x["cost_" + ccy]))
            for x in calls
            if x.get("cost_" + ccy) is not None
        )
        assert amount == Decimal(str(cost["total"][ccy + "_known"]))
    for j in (0, 1):
        total = sum(
            Decimal(str(x["cost_interval_usd"][j]))
            for x in calls
            if x["status"] == "ok"
        )
        assert total == Decimal(str(cost["total"]["usd_usage_interval"][j]))
    for field, key in (
        ("input", "prompt_tokens"),
        ("output", "completion_tokens"),
        ("cache_hit", "prompt_cache_hit_tokens"),
        ("cache_miss", "prompt_cache_miss_tokens"),
        ("total_tokens", "total_tokens"),
    ):
        assert (
            sum((r.get("usage") or {}).get(key, 0) for r in calls)
            == cost["total"][field]
        )
    ops = lines("tool_calls.redacted.jsonl")
    assert dict(Counter(x["name"] for x in ops)) == cost["task_tools"]
    cal = [
        x for x in lines("replay_events.redacted.jsonl") if x["series"] == "calibration"
    ]
    assert [
        x["dispatched"]
        for x in cal
        if x["arm"] == "HW" and x["id"] in ("F04", "F05", "N02")
    ] == [3, 2, 1]
    assert all(
        not x["dispatched"]
        for x in cal
        if x["arm"] == "O" and x["id"] in ("F04", "F05", "N02")
    )
    for record in jsonfile("asset_manifest.json").values():
        for f, h in record["files"].items():
            assert h == sha((ROOT / f).read_bytes())
    tested = json.loads((ROOT / "assets/fd7/tested_manifest.json").read_bytes())
    assert set(tested) == {row["id"] for row in attempts}
    for rec in tested.values():
        for name, h in rec["files"].items():
            assert sha((ROOT / name).read_bytes()) == h
    closure = jsonfile("closure.json")
    assert closure["sealed"] and not closure["fd8_authorized"]
    return len(manifest()["files"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["write", "verify"])
    if ap.parse_args().action == "write":
        MANIFEST.write_text(
            json.dumps(manifest(), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf8",
            newline="\n",
        )
    print(verify())
