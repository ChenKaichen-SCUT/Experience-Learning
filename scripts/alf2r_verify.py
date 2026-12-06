"""Public-only verification. 'seal' also compares public output with private source and evaluation strings."""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "protocol/alf2_r"
R = ROOT / "reports/alf2_r"
A = ROOT / "assets/alf2_r"


def read(p):
    return json.loads(p.read_bytes())


def lines(p):
    return [json.loads(x) for x in p.read_bytes().splitlines() if x]


def h(b):
    return hashlib.sha256(b).hexdigest()


def hashfile(p):
    return h(p.read_bytes())


def canonical(v):
    return h(
        json.dumps(
            v, ensure_ascii=False, separators=(",", ":"), sort_keys=True
        ).encode()
    )


def paths():
    dirs = (P, R, A, ROOT / "docs/alf2_r")
    return sorted(
        {
            p
            for d in dirs
            for p in d.rglob("*")
            if p.is_file() and p != R / "manifest.json"
        }
        | set((ROOT / "scripts").glob("alf2r_*.py"))
        | set((ROOT / "tests").glob("test_recovery_alf2r*.py"))
    )


def key_hashes(files):
    return {p.relative_to(ROOT).as_posix(): hashfile(p) for p in files}


def check_privacy():
    W = ROOT / ".local/alf2_r"
    W2 = ROOT / ".local/alf2"
    forbidden = set()
    ordinary = set()
    for name in ("alf0", "alf1", "alf2"):
        for r in read(ROOT / ".local" / name / "selected/selected.json").values():
            forbidden.add(r["path"].encode())
    for f in (W / "custodian").glob("C*.json"):
        ordinary.add(read(f)["observation"].strip().encode())
    for f in (W / "materials").glob("B*.json"):
        for run in read(f):
            ordinary.add(run["reset"].strip().encode())
            for e in run["events"]:
                s = e["after"].strip()
                if len(s) > 42 and re.search(r"\b[a-z]+ \d+\b", s, re.I):
                    ordinary.add(s.encode())
    # Compare distinct task-specific ordinary observations once, including the new games.
    for f in (W / "episodes").glob("C*/d*.event.json"):
        s = read(f)["after"]["observation"].strip()
        if len(s) > 42 and re.search(r"\b[a-z]+ \d+\b", s, re.I):
            ordinary.add(s.encode())
    files = paths()
    for p in files:
        b = p.read_bytes()
        assert not any(v in b for v in forbidden), p
        assert not re.search(
            rb"trial_T[0-9]{8}|sk-[A-Za-z0-9]{24,}|[A-Za-z]:\\Users\\", b
        ), p
        if p.is_relative_to(R) or p.is_relative_to(A):
            assert not any(v in b for v in ordinary), p
            if p.suffix in (".json", ".jsonl"):
                assert not re.search(
                    rb'"(?:messages|admissible|pddl_problem|pddl_domain|exact_excerpt|reasoning_content)"\s*:',
                    b,
                ), p
    return len(forbidden), len(ordinary)


def verify(check_manifest=True):
    if not __debug__:
        raise ValueError("Use Python without -O")
    if check_manifest:
        assert key_hashes(paths()) == read(R / "manifest.json")["files"]
    for lock in ("freeze", "asset_freeze"):
        assert all(
            hashfile(ROOT / n) == v
            for n, v in read(P / (lock + ".json"))["files"].items()
        )
    legacy = read(ROOT / "reports/alf2/manifest.json")
    assert (
        all(hashfile(ROOT / k) == v for k, v in legacy["files"].items())
        and len(legacy["files"]) == 73
    )
    source = read(P / "source_import.lock.json")
    assert (
        source["cached_confirmations"] == 3701
        and source["natural_runs"] == 90
        and source["new_source_steps"] == 0
    )
    inherited = read(P / "inherited_sample.lock.json")
    old = read(ROOT / "protocol/alf2/sample_manifest.json")
    assert (
        old["queue"] == inherited["queue"]
        and old["games"] == inherited["games"]
        and canonical(old["paired_seeds"]) == inherited["paired_seed_digest"]
    )
    assert len({r["floor_cluster"] for r in old["games"].values()}) == 24
    ds = lines(R / "diagnostic_results.jsonl")
    dsum = read(R / "diagnostic_summary.json")
    receipts = lines(R / "learning_receipts.redacted.jsonl")
    assert (
        len(ds) == 18
        and len(receipts) == 34
        and len({(r["stage"], r["label"]) for r in receipts}) == 34
    )
    identical = defaultdict(list)
    for r in receipts:
        identical[r["request_sha256"]].append(r["label"])
    assert [sorted(group) for group in identical.values() if len(group) > 1] == [
        ["D06-B", "D06-C"]
    ]
    specs = read(P / "wire_plan.json")
    for d in ds:
        assert (
            len(d["items"]) == 4
            and d["wire"] == specs["diagnostics"][d["label"] + "-" + d["arm"]]["wire"]
        )
        for q in d["items"]:
            assert q["correct"] == (q["code"] == q["key"])
    for a in "ABC":
        rs = [r for r in ds if r["arm"] == a]
        assert len(rs) == 6
        assert (
            sum(q["correct"] for r in rs for q in r["items"])
            == dsum["arms"][a]["correct"]
        )
        assert (
            sum(q["critical"] and not q["correct"] for r in rs for q in r["items"])
            == dsum["arms"][a]["critical_errors"]
        )
    chosen = min(
        "BC",
        key=lambda a: (
            dsum["arms"][a]["critical_errors"],
            -dsum["arms"][a]["correct"],
            a != "C",
        ),
    )
    assert chosen == read(P / "representation_decision.json")["representation"]
    audit = lines(R / "candidate_audit.jsonl")
    asset = read(P / "asset_freeze.json")
    active = asset["arms"]
    history = asset["route"]
    assert len(audit) == 16 and (("L" in active) != ("T" in active))
    admitted = {
        a: [c["id"] for c in audit if c["arm"] == a and c["review"]["admit"]]
        for a in ("G", "L")
    }
    for r in audit:
        if r["review"]["admit"]:
            assert not r["errors"] and set(r["fields"]) == {
                "WHEN",
                "DO",
                "CHECK",
                "EXCEPT",
            }
            if r["arm"] == "L":
                assert {e["outcome"] == "won" for e in r["bound"]} == {True, False}
    orig = (P / "prompts/actor.txt").read_text(encoding="utf8").strip()
    assert h(orig.encode()) == asset["systems"]["O"]
    for a in active:
        if a == "O":
            continue
        obj = asset["assets"][a]
        if a == "T":
            assert (
                history == "T"
                and obj["refs"]
                and obj["tokens"] <= obj["max_capacity"] <= 1200
                and not (A / "T.md").exists()
            )
        else:
            body = (A / (a + ".md")).read_text(encoding="utf8")
            parts = []
            for c in obj["kept"]:
                it = next(r for r in audit if r["id"] == c and r["review"]["admit"])
                parts.append(
                    "\n".join(
                        k.title() + ": " + it["fields"][k]
                        for k in ("WHEN", "DO", "CHECK", "EXCEPT")
                    )
                )
            assert (
                body == "\n\n".join(parts)
                and h(body.encode()) == obj["sha256"]
                and obj["tokens"] <= 600
                and len(parts) <= 6
            )
            assert (
                h(
                    (
                        orig
                        + "\n\nAdditional task guidance (apply only when its conditions hold):\n"
                        + body
                    ).encode()
                )
                == asset["systems"][a]
            )
    assert (P / "main_seal.json").exists() and asset["new_game_resets"] == 0
    queue = asset["queue"]
    rows = lines(R / "task_results.jsonl")
    dis = lines(R / "slot_disposition.jsonl")
    assert len(rows) == len(queue) == 24 * len(active) and len(dis) == 72
    assert [x["run"] for x in queue] == [r["run"] for r in rows]
    assert [e["original_slot"] for e in dis] == [q["run"] for q in inherited["queue"]]
    es = defaultdict(list)
    games = lines(R / "per_game.jsonl")
    by = {r["run"]: r for r in rows}
    for e in lines(R / "behavior_events.redacted.jsonl"):
        es[e["run"]].append(e)
    seal = read(P / "main_seal.json")["files"]
    replay = read(R / "replay_verification.json")
    rr = {r["run"]: r for r in replay["runs"]}
    for r in rows:
        name = r["run"]
        trace = es[name]
        prev = r["reset_sha256"]
        assert seal[name] == r["source_result_sha256"] == rr[name]["result_sha256"]
        assert len(trace) == rr[name]["decisions"] == r["decisions"] <= 50
        assert (
            sum(e["dispatched"] for e in trace) == rr[name]["steps"] == r["steps"] <= 50
        )
        for i, e in enumerate(trace, 1):
            assert (
                e["d"] == i and e["chain_previous"] == prev and e["origin"] == "model"
            )
            assert (
                e["actual_model_seed"]
                == old["paired_seeds"][r["case"]][i - 1]["actual"]
            )
            prev = e["canonical_event_sha256"]
        assert (
            prev == rr[name]["end_chain"]
            and r["system_sha256"] == asset["systems"][r["arm"]]
        )
        if r["status"] != "technical_unknown":
            assert trace[-1]["won"] == r["won"] == (r["status"] == "won")
            if r["won"]:
                assert trace[-1]["score"] > 0 and trace[-1]["done"]
    comp = read(R / "comparison_summary.json")
    for a in active:
        assert (
            sum(r["arm"] == a and r["won"] is True for r in rows)
            == comp["rates"][a]["won"]
        )
    for pair, d in comp["comparisons"].items():
        a, b = d["from_arm"], d["to_arm"]
        assert d["rescue"] == sum(g[a] is False and g[b] is True for g in games)
        assert d["regression"] == sum(g[a] is True and g[b] is False for g in games)
        assert d["net_wins"] == d["rescue"] - d["regression"]
        assert d["both_win"] == sum(g[a] is True and g[b] is True for g in games)
    cp = lines(R / "recovery_events.redacted.jsonl")
    beh = read(R / "behavior_summary.json")
    for a in active:
        for k in ("R1", "R3", "S3"):
            subset = [e for e in cp if by[e["run"]]["arm"] == a and e["type"] == k]
            assert len(subset) == beh[a]["by_trigger"][k]["segments"]
            assert (
                sum(not e["censored"] for e in subset)
                == beh[a]["by_trigger"][k]["opportunities"]
            )
    probes = lines(R / "prefix_probes.jsonl")
    assert len(probes) <= 6 and (history == "L" or not probes)
    for row in probes:
        assert row["original_state_replay_verified"]
    ledger = read(R / "cost_summary.json")
    assert ledger["diagnostic_calls"] == 18 and ledger["proposal_calls"] == 16
    assert ledger["formal_calls"] == sum(r["local_generations"] for r in rows)
    assert ledger["probe_calls"] == len(probes) and ledger[
        "local_confirmed_calls"
    ] == 34 + ledger["formal_calls"] + len(probes)
    for k in (
        "remote_model_requests",
        "remote_api_usd",
        "purchased_compute_usd",
        "judge_model_calls",
        "merge_calls",
        "format_repair_calls",
    ):
        assert ledger[k] == 0
    assert (
        sum(r["steps"] for r in rows) == replay["steps"] == ledger["formal_env_steps"]
    )
    assert read(R / "closure.json")["ALF3_started"] is False
    print(
        f"Verified {len(paths())} release entries, 34 learning/diagnostic calls, {len(rows)} first attempts, {replay['steps']} replayed actions, {len(probes)} probes; route {history}."
    )


def seal():
    print("Private leakage checks", check_privacy())
    verify(False)
    f = R / "manifest.json"
    value = dict(algorithm="SHA256", files=key_hashes(paths()))
    if f.exists():
        assert value == read(f)
    else:
        f.write_bytes((json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())
    verify()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("verify", "seal"))
    {"verify": verify, "seal": seal}[parser.parse_args().mode]()
