"""Verify public ALF2 files with Python's standard library. 'seal' adds private leak checks."""

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "reports/alf2"
P = ROOT / "protocol/alf2"


def read(p):
    return json.loads(p.read_bytes())


def lines(p):
    return [json.loads(s) for s in p.read_bytes().splitlines() if s]


def hashfile(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def hashstr(s):
    return hashlib.sha256(s.encode()).hexdigest()


def seed(text):
    return int(hashstr(text)[:8], 16) % 2147483647


def public_files():
    dirs = [P, R, ROOT / "assets/alf2", ROOT / "docs/alf2"]
    return sorted(
        {
            p
            for d in dirs
            for p in d.rglob("*")
            if p.is_file() and p != R / "manifest.json"
        }
        | set((ROOT / "scripts").glob("alf2_*.py"))
        | set((ROOT / "tests").glob("test_alf2*.py"))
    )


def hashes(paths):
    return {p.relative_to(ROOT).as_posix(): hashfile(p) for p in paths}


def privacy(paths):
    private = ROOT / ".local"
    assert not (private / "alf2/custodian").exists()
    forbidden = set()
    targeted_observations = set()
    generic = {
        "Nothing happens.",
        "Invalid response format. Return exactly one line: ACTION: <one environment command>, or STOP.",
    }
    for name in ("alf0", "alf1", "alf2"):
        for v in read(private / name / "selected/selected.json").values():
            forbidden.add(v["path"].encode())
    for f in (private / "alf2/imports").glob("B*.json"):
        for run in read(f):
            for ev in run["timeline"]:
                obs = (ev.get("feedback") or ev.get("observation") or "").strip()
                if (
                    len(obs) > 32
                    and obs not in generic
                    and re.search(r"\b[a-z]+ \d+\b", obs, re.I)
                ):
                    targeted_observations.add(obs.encode())
    for p in paths:
        data = p.read_bytes()
        assert not re.search(
            rb"trial_T\d{8}|sk-[a-zA-Z0-9]{24,}|[A-Za-z]:\\(?:Users|Experience Learning)\\",
            data,
        ), p
        assert not any(s in data for s in forbidden), p
        if p.is_relative_to(R) or p.is_relative_to(ROOT / "assets/alf2"):
            assert not any(s in data for s in targeted_observations), p
            if p.suffix in (".json", ".jsonl"):
                assert not re.search(
                    rb'"(?:messages|admissible|pddl_problem|pddl_domain|raw_response|exact_excerpt)"\s*:',
                    data,
                ), p
    return len(forbidden), len(targeted_observations)


def verify():
    if not __debug__:
        raise RuntimeError("Run without Python -O")
    paths = public_files()
    assert hashes(paths) == read(R / "manifest.json")["files"]
    freeze = read(P / "freeze.json")
    assert all(hashfile(ROOT / n) == h for n, h in freeze["files"].items())
    for name in ("model.lock.json", "environment.lock.json", "data.lock.json"):
        assert hashfile(P / name) == hashfile(ROOT / "protocol/alf1" / name)
    sample = read(P / "sample_manifest.json")
    audit = read(P / "exposure_audit.json")
    queue = lines(R / "planned_slots.jsonl")
    assert (
        queue == sample["queue"] and len(queue) == len({s["run"] for s in queue}) == 72
    )
    assert {r["arm"] for r in queue} == {"O", "G", "L"}
    assert Counter(r["kind"] for r in sample["games"].values()) == {
        k: 4 for k in range(1, 7)
    }
    assert (
        len({r["floor_cluster"] for r in sample["games"].values()}) == 24
        and audit["known_games"] == 37
        and not audit["overlapping_floors"]
    )
    assert not set(audit["known_floors"]) & {
        r["floor_cluster"] for r in sample["games"].values()
    }
    for c, rows in sample["paired_seeds"].items():
        assert [s["actual"] for s in rows] == [
            seed(f"ALF2-v1|eval|{c}|d{n:03}") for n in range(1, 51)
        ]
        assert sample["probe_seeds"][c] == [
            seed(f"ALF2-v1|probe|{c}|d{n:03}") for n in range(1, 51)
        ]
    assert Counter(s["arm"] for s in queue[::3]) == dict(O=8, G=8, L=8)
    src = lines(R / "source_inventory.jsonl")
    assert (
        len(src) == 90
        and sum(r["status"] == "won" for r in src) == 27
        and sum(r["decisions"] for r in src) == 3701
    )
    source = read(P / "source_selection.json")
    assert len(source["pairs"]) == 13 and len(source["guard_ids"]) == 5
    for c, v in source["cases"].items():
        if v["category"] in ("mixed", "guard"):
            wins = sorted(
                (r for r in src if r["case"] == c and r["full_observed_win"]),
                key=lambda r: (r["decisions"], r["steps"], r["repeat"]),
            )
            assert wins[0]["run"] == v["reference"]
            assert read(R / "source_goal_checks.json")[c]["checks"][
                "complete_observed_substeps"
            ]
    assert source["cases"]["B13"]["category"] == "abnormal"
    src1 = read(ROOT / "protocol/alf1/main_seal.json")["files"]
    assert all(src1[r["run"]] == r["result_sha256"] for r in src)
    proposals = lines(R / "learning_admission.jsonl")
    receipts = lines(R / "learning_receipts.redacted.jsonl")
    assert len(proposals) == 16 and all(
        not p["admit"] and p["issues"] for p in proposals
    )
    assert len(receipts) == 20 and len({r["request_sha256"] for r in receipts}) == 20
    for arm in ("G", "L"):
        a = [m for m in receipts if m["arm"] == arm]
        assert Counter(m["stage"] for m in a) == dict(candidate=8, merge=1, repair=1)
        for m in a:
            assert m["seed"] == seed("ALF2-v1|" + m["seed_namespace"])
            assert (
                m["finish"] == "stop"
                and m["counted"] == m["usage"]["prompt_tokens"]
                and m["remote_model_requests"] == 0
            )
        fin = read(R / "asset_comparison.json")[arm]
        assert not fin["admitted"] and not fin["consolidated"]
        assert (
            fin["calls"][-1]["parsed_rule_count"] == 6
            and fin["calls"][-1]["unadmitted_references"] >= 6
            and not fin["calls"][-1]["valid_empty"]
        )
        assert not (ROOT / "assets/alf2" / (arm + ".md")).exists()
    quote_rows = [q for p in proposals if p["arm"] == "L" for q in p["evidence"]]
    assert (
        len(quote_rows) == 25
        and sum(q["exact_match"] and q["side_matches"] for q in quote_rows) == 15
    )
    dual = [
        p["id"]
        for p in proposals
        if p["arm"] == "L"
        and {
            q["claimed_side"]
            for q in p["evidence"]
            if q["exact_match"] and q["side_matches"]
        }
        == {"success", "failure"}
    ]
    assert dual == ["B03"]
    assert (
        all(p["claimed_support"] == "observed_only" for p in proposals)
        and read(R / "asset_comparison.json")["L"]["guard_text"] == "all five complete"
    )
    assert (
        not (P / "asset_freeze.json").exists() and not (P / "main_seal.json").exists()
    )
    disp = lines(R / "slot_disposition.jsonl")
    assert [x["run"] for x in disp] == [x["run"] for x in queue]
    assert all(
        x["status"] == "not_started"
        and x["official_won"] is None
        and x["decisions"] is None
        for x in disp
    )
    games = lines(R / "per_game.jsonl")
    assert len(games) == 24 and all(
        set(g["official_won"].values()) == {None} for g in games
    )
    assert len(lines(R / "per_family.jsonl")) == 6
    cmp = read(R / "comparison_summary.json")
    assert all(
        g["not_started"] == g["planned"] == 24 and g["rate"] is None
        for g in cmp["arms"].values()
    )
    assert all(
        v["both_scored"] == 0 and v["rate_difference"] is None
        for v in cmp["pairs"].values()
    )
    assert not any(
        lines(R / n)
        for n in (
            "task_results.jsonl",
            "prefix_probes.jsonl",
            "behavior_events.redacted.jsonl",
            "recovery_events.jsonl",
            "paired_cases.jsonl",
        )
    )
    stop = read(P / "stage_stop.json")
    assert (
        stop["formal_planned"] == 72
        and stop["formal_started"] == stop["formal_scored"] == 0
    )
    assert (
        stop["stage"] == "asset_admission"
        and stop["new_game_resets"] == 0
        and not read(P / "diagnostic_gate.json")["open"]
    )
    cost = read(R / "cost_summary.json")
    mt = read(R / "runtime_metrics.json")["model"]
    assert (
        cost["local_generations"]
        == mt["generations"]
        == len(receipts)
        == read(R / "learning_replay.json")["requests"]
    )
    for k in ("input_tokens", "generated_tokens"):
        assert (
            sum(
                m["usage"][
                    "prompt_tokens" if k == "input_tokens" else "completion_tokens"
                ]
                for m in receipts
            )
            == cost[k]
            == mt[k]
        )
    for k in (
        "remote_model_requests",
        "api_usd",
        "purchased_compute_usd",
        "model_judge_requests",
        "formal_generations",
        "probe_generations",
        "formal_env_steps",
    ):
        assert cost[k] == 0
    legacy = read(R / "closure.json")
    assert (
        all(hashfile(ROOT / n) == h for n, h in legacy["legacy_manifests"].items())
        and not legacy["ALF3_started"]
    )
    assert (
        hashfile(ROOT / "reports/alf1/manifest.json") == legacy["alf1_release_sha256"]
    )
    print(
        f"Verified {len(paths)} public release entries, 90 source trajectories, 20 learning responses, 15/25 aligned historical quotations, 72 unstarted, zero remote requests."
    )


def seal():
    paths = public_files()
    n, m = privacy(paths)
    dest = R / "manifest.json"
    value = dict(algorithm="SHA256", files=hashes(paths))
    if dest.exists():
        assert read(dest) == value
    else:
        dest.write_bytes(
            (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
        )
    print(
        f"Privacy checked {n} private paths and {m} source-specific ordinary observations."
    )
    verify()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command", choices=("seal", "verify"))
    {"seal": seal, "verify": verify}[cli.parse_args().command]()
