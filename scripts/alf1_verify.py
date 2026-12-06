"""Public ALF1 release integrity and independent arithmetic checks. Python standard library."""

import argparse
import hashlib
import itertools
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "protocol/alf1"
R = ROOT / "reports/alf1"
FAIL = {"budget_exhausted", "env_terminal_not_won", "agent_stop"}


def read(path):
    return json.loads(path.read_bytes())


def lines(path):
    return [json.loads(x) for x in path.read_bytes().splitlines() if x]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def release_paths():
    dirs = [P, R, ROOT / "docs/alf1"]
    return sorted(
        set(
            [
                p
                for d in dirs
                for p in d.iterdir()
                if p.is_file() and p != R / "manifest.json"
            ]
            + list((ROOT / "scripts").glob("alf1_*.py"))
            + list((ROOT / "tests").glob("test_alf1*.py"))
        )
    )


def verify():
    if not __debug__:
        raise RuntimeError("Verification requires standard Python assertions; omit -O.")
    manifest = read(R / "manifest.json")
    local = release_paths()
    assert {p.relative_to(ROOT).as_posix(): digest(p) for p in local} == manifest[
        "files"
    ]
    for name, h in read(P / "freeze.json")["files"].items():
        assert digest(ROOT / name) == h, name
    subprocess.run(
        [sys.executable, str(ROOT / "scripts/verify_alf0_release.py"), "verify"],
        cwd=ROOT,
        check=True,
    )
    slots = lines(R / "planned_slots.jsonl")
    sample = read(P / "sample_manifest.json")
    assert len(slots) == 120 and [s["run"] for s in slots] == [
        s["run"] for s in sample["queue"]
    ]
    assert (
        len({s["run"] for s in slots}) == 120 and len({s["case"] for s in slots}) == 30
    )
    assert Counter(g["kind"] for g in sample["games"].values()) == Counter(
        {k: 5 for k in range(1, 7)}
    )
    rows = lines(R / "task_results.jsonl")
    main = [r for r in rows if r["phase"] in {"core", "reserve"}]
    diag = [r for r in rows if r["phase"] in {"menu", "prefix"}]
    assert {r["run"] for r in rows} == set(read(P / "main_seal.json")["files"]) | set(
        read(P / "diagnostic_seal.json")["files"]
    )
    ids = {r["run"]: r for r in rows}
    assert len(ids) == len(rows)
    for r in rows:
        name = "main" if r in main else "diagnostic"
        assert (
            read(P / (name + "_seal.json"))["files"][r["run"]]
            == r["source_result_sha256"]
        )
    att = {s["run"]: s for s in slots}
    assert all(att[r["run"]]["status"] == r["status"] for r in main)
    events = defaultdict(list)
    for e in lines(R / "behavior_events.redacted.jsonl"):
        events[e["run"]].append(e)
    checked = read(R / "replay_verification.json")
    assert (
        len(checked["runs"]) == len(rows) == checked["runs_verified"]
        and checked["local_generations"] == 0
    )
    replay = {r["run"]: r for r in checked["runs"]}

    for r in rows:
        es = events[r["run"]]
        assert (
            len(es) == r["decisions"] <= 50
            and sum(e["dispatched"] for e in es) == r["steps"] <= 50
        )
        assert r["steps"] == r["listed"] + r["unlisted"]
        assert r["nothing"] == sum(e["nothing"] for e in es) and r[
            "off_menu_rejected"
        ] == sum(e["off_menu_rejected"] for e in es)
        assert (
            r["local_generations"]
            == sum(e["origin"] == "model" for e in es)
            == replay[r["run"]]["confirmed_cached_responses"]
        )
        assert replay[r["run"]]["result_sha256"] == r["source_result_sha256"]
        steps = 0
        for i, e in enumerate(es, 1):
            steps += int(e["dispatched"])
            assert e["d"] == i and e["step"] == steps
            assert e["before_sha256"] == (
                es[i - 2]["after_sha256"] if i > 1 else r["reset_sha256"]
            )
            if e["origin"] == "model":
                assert e["request_sha256"] and e["response_sha256"]
                ns = (
                    f"{r['case']}|r{r['repeat']}"
                    if r["phase"] in {"core", "reserve"}
                    else r["phase"] + "|" + r["case"]
                )
                seed_bytes = f"ALF1-v1|{ns}|d{i:03}".encode()
                expected = (
                    int(hashlib.sha256(seed_bytes).hexdigest()[:8], 16) % 2147483647
                )
                assert e["actual_model_seed"] == expected
            else:
                assert e["actual_model_seed"] is None
            if r["arm"] != "Menu":
                assert e["prefix_sha256"] == e["visible_sha256"]
            else:
                assert e["prefix_sha256"] != e["visible_sha256"]
        if es and r["status"] != "technical_unknown":
            assert (r["status"] == "won") == es[-1]["won"] == r["won"]
            if r["status"] == "won":
                assert es[-1]["done"] and es[-1]["score"] > 0
            if r["status"] == "budget_exhausted":
                assert max(len(es), steps) == 50
    core = [r for r in main if r["phase"] == "core"]

    def mixed(rows):
        return sorted(
            c
            for c in sample["games"]
            if any(r["case"] == c and r["status"] == "won" for r in rows)
            and any(r["case"] == c and r["status"] in FAIL for r in rows)
        )

    gate = read(P / "reserve_gate.json")
    mc = mixed(core)
    assert (
        len(core) == 90
        and gate["mixed"] == mc
        and gate["kinds"] == sorted({sample["games"][c]["kind"] for c in mc})
    )
    assert gate["core_sha256"] == digest(P / "core_seal.json")
    assert (len(main), gate["decision"]) == (
        (90, "closed") if len(mc) >= 6 and len(gate["kinds"]) >= 2 else (120, "open")
    )
    assert all(
        sum(r["case"] == c for r in main) == len(main) // 30 for c in sample["games"]
    )
    assert (
        len(diag) <= 12
        and max(Counter(r["phase"] for r in diag).values(), default=0) <= 8
    )
    dg = read(P / "diagnostic_gate.json")
    assert dg["main_sha256"] == digest(P / "main_seal.json")
    assert [d["run"] for d in dg["queue"]] == [d["run"] for d in diag]
    assert read(P / "freeze.json")["utc"] < min(r["start_utc"] for r in core)
    assert (
        max(r["end_utc"] for r in core)
        <= read(P / "core_seal.json")["utc"]
        <= gate["utc"]
    )
    assert all(gate["utc"] <= r["start_utc"] for r in main if r["phase"] == "reserve")
    assert (
        max(r["end_utc"] for r in main)
        <= read(P / "main_seal.json")["utc"]
        <= dg["utc"]
    )
    assert all(dg["utc"] <= r["start_utc"] for r in diag)
    assert all(r["end_utc"] <= read(P / "diagnostic_seal.json")["utc"] for r in diag)
    assert read(P / "diagnostic_seal.json")["utc"] <= checked["start_utc"]
    eligible = defaultdict(list)
    for r in sorted(main, key=lambda r: (r["case"], r["repeat"])):
        if (
            r["status"] in FAIL
            and r["off_menu_rejected"] >= 10
            and 5 * r["off_menu_rejected"] >= 2 * r["steps"]
        ):
            eligible[r["case"]].append(r["run"])
    assert dict(eligible) == dg["menu"]["eligible"]
    for pair in lines(R / "menu_pairs.jsonl"):
        if "free" not in pair:
            continue
        f, m = ids[pair["free"]["run"]], ids[pair["menu"]["run"]]
        assert f["run_seed"] == m["run_seed"] and f["reset_sha256"] == m["reset_sha256"]
        assert pair["delta_rejected"] == m["off_menu_rejected"] - f["off_menu_rejected"]
    for pair in lines(R / "prefix_interventions.jsonl"):
        if "arms" not in pair:
            continue
        a, b = [events[pair["arms"][arm]["run"]] for arm in ("a", "b")]
        n = pair["decision"]
        assert all(x["origin"] == "common_prefix" for x in a[: n - 1] + b[: n - 1])
        assert a[n - 1]["origin"] == b[n - 1]["origin"] == "forced_action"
        assert (
            a[n - 1]["before_sha256"]
            == b[n - 1]["before_sha256"]
            == pair["before_sha256"]
        )
        assert (
            a[n - 1]["prefix_sha256"]
            == b[n - 1]["prefix_sha256"]
            == pair["prefix_sha256"]
        )
        assert a[n - 1]["command_sha256"] != b[n - 1]["command_sha256"]
    pairs = lines(R / "pair_results.jsonl")
    assert len(pairs) == sum(
        1
        for c in sample["games"]
        for _ in itertools.combinations([r for r in main if r["case"] == c], 2)
    )
    for p in pairs:
        x, y = (events[s] for s in p["runs"])
        i = next(
            (
                n
                for n, (a, b) in enumerate(zip(x, y), 1)
                if (a["kind"], a["command_sha256"]) != (b["kind"], b["command_sha256"])
            ),
            None,
        )
        if i is None and len(x) != len(y):
            i = min(len(x), len(y)) + 1
        assert i == p["first_command_difference"]
    sm = read(R / "outcome_summary.json")
    assert sm["natural_mixed_games"] == mixed(main)
    for scope, rs in (("core", core), ("cumulative", main)):
        q = sm["groups"][scope]
        assert q["wins"] == sum(r["status"] == "won" for r in rs) and q[
            "failures"
        ] == sum(r["status"] in FAIL for r in rs)
        for k in range(1, 7):
            family = next(
                f
                for f in lines(R / "per_family.jsonl")
                if f["scope"] == scope and f["kind"] == k
            )
            assert family["wins"] == sum(
                r["kind"] == k and r["status"] == "won" for r in rs
            )
    shortcut = read(R / "goal_audit.json")["observed_clean_only_win"]
    route = events[shortcut["run"]]
    assert route[-1]["won"] and route[-1]["feedback"] == "clean"
    assert not any(e["verb"] in ("put", "move") for e in route)
    eligible = {
        c["case"]
        for c in lines(R / "case_packets.jsonl")
        if c["matched_natural_opportunity"]
    }
    assert eligible == set(sm["same_return_opportunity_games"])
    for e in lines(R / "learning_opportunities.jsonl"):
        if e.get("level") == "D2":
            assert e["case"] in eligible and e["evidence"]
    cost = read(R / "cost_summary.json")
    assert (
        cost["local_generations"]
        == sum(r["local_generations"] for r in rows)
        + read(R / "preflight.json")["model_request_count"]
    )
    assert sum(cost["local_by_phase"].values()) == cost["local_generations"]
    assert (
        0
        == cost["remote_model_requests"]
        == cost["api_fees"]
        == cost["purchased_compute"]
        == cost["model_judge_requests"]
    )
    close = read(R / "closure.json")
    assert (
        close["owned_workers_remaining"] == []
        and close["owned_model_listeners_remaining"] == []
        and not close["ALF2_started"]
    )
    print(
        f"ALF1 verified: {len(local)} manifest entries, {len(main)} main, {len(diag)} diagnostic, {checked['steps']} replayed steps, {cost['local_generations']} local generations."
    )


def seal():
    files = release_paths()
    for p in files:
        b = p.read_bytes()
        assert not re.search(rb"trial_T[0-9]{8}|sk-[A-Za-z0-9]{32,}", b), p
    # Cross-check against the local private identities before publishing a release.
    private = ROOT / ".local/alf1"
    selected = read(private / "selected/selected.json")
    unique = set()
    for c, r in selected.items():
        unique.add(r["path"].encode())
        unique.add(
            read(private / "prep/resets" / (c + ".json"))["observation"]
            .strip()
            .encode()
        )
    for p in files:
        if p.is_relative_to(R) or p.is_relative_to(P):
            data = p.read_bytes()
            assert not any(x in data for x in unique), p
    manifest = dict(
        algorithm="SHA256",
        files={p.relative_to(ROOT).as_posix(): digest(p) for p in files},
    )
    target = R / "manifest.json"
    if target.exists():
        assert manifest == read(target)
    else:
        target.write_bytes(
            (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode()
        )
    verify()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command", choices=["seal", "verify"])
    {"seal": seal, "verify": verify}[cli.parse_args().command]()
