"""Standard-library-only public release checks and workstation-only privacy scan."""

import argparse
import hashlib
import json
import re
import runpy
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "reports/alf3"
P = ROOT / "protocol/alf3"
W = ROOT / ".local/alf3"
ARMS = ("O", "T", "S", "ST")


def read(p):
    return json.loads(p.read_bytes())


def rows(p):
    return [json.loads(x) for x in p.read_bytes().splitlines() if x]


def h(b):
    return hashlib.sha256(b).hexdigest()


def digest(o):
    return h(
        json.dumps(
            o, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    )


def paths():
    originals = {R / "manifest.json", ROOT / "tests/test_alf3_state.py"}
    return sorted(
        (
            {
                p
                for q in (P, R, ROOT / "docs/alf3", ROOT / "assets/alf3")
                for p in q.rglob("*")
                if p.is_file()
            }
            | set((ROOT / "scripts").glob("alf3_*.py"))
            | set((ROOT / "tests").glob("test_alf3*.py"))
        )
        - originals
    )


def hashes():
    return {p.relative_to(ROOT).as_posix(): h(p.read_bytes()) for p in paths()}


def expected_seed(ns, c, i):
    raw = int(h(f"ALF3-v1|{ns}|{c}|d{i:03}".encode())[:8], 16)
    return dict(raw=raw, actual=raw % 2147483647)


def privacy():
    secrets = set()
    ordinary = set()
    goals = set()
    for n in ("alf0", "alf1", "alf2", "alf3"):
        for v in read(ROOT / ".local" / n / "selected/selected.json").values():
            secrets.add(v["path"].encode())
    for n in ("alf0", "alf1", "alf2_r", "alf3"):
        folders = ROOT / ".local" / n / "episodes"
        for f in folders.glob("*/reset.json"):
            text = read(f)["observation"].strip()
            ordinary.add(text.encode())
            goal = next(
                (s for s in text.splitlines() if s.startswith("Your task is to: ")),
                None,
            )
            if goal:
                goals.add(goal.encode())
        for f in folders.glob("*/d*.event.json"):
            text = read(f)["after"]["observation"].strip()
            if len(text) > 42 and re.search(r"\b[a-z]+ \d+\b", text, re.I):
                ordinary.add(text.encode())
    complete_t = (ROOT / ".local/alf2_r/assets/T.md").read_bytes()
    for p in paths():
        b = p.read_bytes()
        assert complete_t not in b and not any(s in b for s in secrets), p
        assert not re.search(
            rb"trial_T[0-9]{8}|sk-[A-Za-z0-9]{24,}|[A-Za-z]:\\Users\\", b
        ), p
        assert not any(v in b for v in goals), ("real task sentence", p)
        if p.is_relative_to(R) or p.is_relative_to(ROOT / "assets/alf3"):
            assert not any(v in b for v in ordinary), ("private observation", p)
            if p.suffix in (".json", ".jsonl"):
                assert not re.search(
                    rb'"(?:messages|admissible|pddl_problem|pddl_domain|reasoning_content|chat_template|expert_plan)"\s*:',
                    b,
                ), p
    return {
        "game_paths": len(secrets),
        "full_task_sentences": len(goals),
        "distinct_private_observations": len(ordinary),
        "private_T_checked": True,
    }


def check(use_manifest=True):
    assert __debug__, "Use Python without -O"
    if use_manifest:
        assert hashes() == read(R / "manifest.json")["files"]
    original = read(P / "public_fixture.lock.json")
    frozen = read(P / "freeze.json")
    for k, sha256 in frozen["files"].items():
        if k == original["original"]:
            assert (
                sha256 == original["frozen_sha256"]
                and h((ROOT / original["published"]).read_bytes())
                == original["published_sha256"]
            )
        else:
            assert h((ROOT / k).read_bytes()) == sha256, k
    for n, sha256 in read(P / "sources.lock.json")["legacy_manifests"].items():
        assert h((ROOT / "reports" / n / "manifest.json").read_bytes()) == sha256
    for n in ("alf1", "alf2", "alf2_r"):
        for k, v in read(ROOT / "reports" / n / "manifest.json")["files"].items():
            assert h((ROOT / k).read_bytes()) == v, k
    archival = read(ROOT / "reports/alf0/manifest.json")
    for k, v in archival.get("files", {}).items():
        assert h((ROOT / k).read_bytes()) == v, k
    lock = read(ROOT / "assets/alf3/history.lock.json")
    assert (
        lock["body_sha256"]
        == frozen["T"]
        == read(ROOT / "protocol/alf2_r/asset_freeze.json")["assets"]["T"]["sha256"]
    )
    systems = lock["system_sha256"]
    assert (
        systems["T"] == systems["ST"]
        and systems["O"] == systems["S"]
        and len(set(systems.values())) == 2
    )
    g = read(P / "sample_manifest.json")
    e = read(P / "exposure_audit.json")
    assert (
        len(g["games"]) == 24
        and e["eligible"] == 3553
        and e["selected_mapping_sha256"] == frozen["selected_sha256"]
    )
    assert (
        len({v["game_sha256"] for v in g["games"].values()})
        == len({v["task_layout_cluster"] for v in g["games"].values()})
        == 24
    )
    fs = {v["floor_cluster"] for v in g["games"].values()}
    assert (
        len(fs) == e["distinct_floors"]
        and sorted(fs & set(e["known_floor_hashes"])) == e["old_floor_overlap"]
    )
    assert e["flow"][-1]["maximum_assignable"] == 24 and all(
        t["maximum_assignable"] < 24 for t in e["flow"][:-1]
    )
    counts = Counter(v["kind"] for v in g["games"].values())
    assert list(sorted(counts.values())) == [4] * 6
    order = rows(R / "planned_slots.jsonl")
    assert order == g["queue"] and len(order) == len({r["run"] for r in order}) == 96
    for j in range(24):
        block = order[4 * j : 4 * j + 4]
        c = "D" + f"{(j % 6) * 4 + j // 6 + 1:02}"
        assert [r["arm"] for r in block] == list(ARMS[j % 4 :] + ARMS[: j % 4]) and all(
            r["case"] == c for r in block
        )
    seedset = set()
    for c, items in g["paired_seeds"].items():
        assert len(items) == 50
        for i, v in enumerate(items, 1):
            assert v == expected_seed("eval", c, i)
            seedset.add(v["actual"])
    assert len(seedset) == 1200
    pplan = read(P / "probe_plan.json")["prefixes"]
    probes = rows(R / "prefix_probes.jsonl")
    assert (
        len(probes) == 16
        and len({r["run"] for r in probes}) == 16
        and len(read(P / "probe_seal.json")["files"]) == 16
    )
    for spec in pplan:
        sub = [r for r in probes if r["probe"] == spec["probe"]]
        for r in sub:
            a = r["arm"]
            assert (
                r["seed"]
                == spec["seed"]
                == expected_seed("probe", spec["probe"], spec["decision"])
            )
            assert (
                r["ordinary_prefix_sha256"] == spec["ordinary_sha256"]
                and r["system_sha256"] == systems[a]
            )
            assert r["state_sha256"] == (spec["state_sha256"] if "S" in a else None)
        assert (
            set(r["arm"] for r in sub) == set(ARMS)
            and spec["seed"]["actual"] not in seedset
        )
        seedset.add(spec["seed"]["actual"])
    keyrows = rows(R / "state_keys_verified.jsonl")
    assert (
        len(keyrows) == 75
        and all(v["pass"] for v in keyrows)
        and read(R / "state_audit.json")["archived_decisions"] == 6791
    )
    assert len(rows(R / "historical_sources.jsonl")) == 162
    tasks = rows(R / "task_results.jsonl")
    seals = read(P / "main_seal.json")["files"]
    assert [v["run"] for v in tasks] == [s["run"] for s in order]
    replays = read(R / "replay_verification.json")
    rr = {v["run"]: v for v in replays["runs"]}
    assert len(rr) == 112 and replays["model_transports"] == 0
    gens = rows(R / "generation_receipts.redacted.jsonl")
    idx = {(r["run"], r["d"]): r for r in gens}
    assert len(gens) == len(idx) and all(v["remote"] == 0 for v in gens)
    cost = read(R / "cost_summary.json")
    assert (
        sum(v["input_tokens"] for v in gens) == cost["input_tokens"]
        and sum(v["output_tokens"] for v in gens) == cost["output_tokens"]
    )
    traces = defaultdict(list)
    states = 0
    state_tokens = 0
    for v in rows(R / "behavior_events.redacted.jsonl"):
        traces[v["run"]].append(v)
    byrun = {r["run"]: r for r in tasks}
    for r in tasks:
        run = r["run"]
        a = r["arm"]
        xs = traces[run]
        assert rr[run]["result_sha256"] == r["source_result_sha256"] == seals[run]
        assert (
            rr[run]["decisions"] == len(xs) == r["decisions"] <= 50
            and rr[run]["steps"] == r["steps"] <= 50
        )
        assert (
            rr[run]["official_won"]
            == r["won"]
            == xs[-1]["won"]
            == (r["status"] == "won")
        )
        assert sum(x["dispatched"] for x in xs) == r["steps"]
        prev = r["reset_sha256"]
        for d, x in enumerate(xs, 1):
            v = idx[run, d]
            assert x["chain_previous"] == prev and x["d"] == d
            assert (
                x["actual_model_seed"]
                == v["seed"]
                == g["paired_seeds"][r["case"]][d - 1]["actual"]
            )
            assert (
                x["system_sha256"] == systems[a]
                and x["response_sha256"] == v["response"]
                and x["request_sha256"] == v["request"]
            )
            assert (x["state_sha256"] is not None) == ("S" in a) and (
                x["state_tokens"] > 0
            ) == ("S" in a)
            states += int("S" in a)
            state_tokens += x["state_tokens"]
            prev = x["canonical_event_sha256"]
        assert prev == rr[run]["end_chain"]
        if r["won"]:
            assert xs[-1]["done"] and xs[-1]["score"] > 0
    for r in probes:
        v = idx[r["run"], r["d"]]
        assert (
            v["request"] == r["request_sha256"]
            and v["response"] == r["response_sha256"]
            and rr[r["run"]]["decisions"] == 1
            and rr[r["run"]]["steps"] == r["dispatched"]
        )
    obj = rows(R / "object_events.redacted.jsonl")
    assert len(obj) == sum(map(len, traces.values()))
    for v in obj:
        assert v["receipt"] == traces[v["run"]][v["d"] - 1]["event_file_sha256"]
    online = read(R / "online_state_validation.json")
    assert online["coverage"]["records"] == states
    cp = rows(R / "recovery_events.redacted.jsonl")
    beh = read(R / "behavior_summary.json")
    for a in ARMS:
        for tag in ("R1", "R3", "S3"):
            subset = [v for v in cp if byrun[v["run"]]["arm"] == a and v["type"] == tag]
            s = beh[a]["by_trigger"][tag]
            assert (
                len(subset) == s["segments"]
                and sum(not v["censored"] for v in subset) == s["opportunities"]
            )
    games = rows(R / "per_game.jsonl")
    comp = read(R / "comparison_summary.json")
    for v in games:
        assert all(v[a] == byrun[v["case"] + "-" + a]["won"] for a in ARMS)
    for a in ARMS:
        assert comp["rates"][a]["won"] == sum(v[a] is True for v in games)
    for name, a, b in [
        ("ST-S", "S", "ST"),
        ("T-O", "O", "T"),
        ("S-O", "O", "S"),
        ("ST-T", "T", "ST"),
        ("ST-O", "O", "ST"),
    ]:
        s = comp["contrasts"][name]
        assert s["rescues"] == [
            v["case"] for v in games if v[a] is False and v[b] is True
        ]
        assert s["regressions"] == [
            v["case"] for v in games if v[a] is True and v[b] is False
        ]
    diff = [
        int(v["ST"]) - int(v["S"]) - int(v["T"]) + int(v["O"])
        for v in games
        if all(v[a] is not None for a in ARMS)
    ]
    assert comp["contrasts"]["interaction"]["difference"] == (
        sum(diff) / len(diff) if diff else None
    )
    assert comp["bootstrap_seed"] == 130603 and comp["draws"] == 10000
    scoring = runpy.run_path(str(ROOT / "scripts/alf3_stats.py"))
    assert scoring["bootstrap"](games) == comp["bootstrap95"]
    projected = scoring["describe"](games)
    assert (
        projected["contrasts"] == comp["contrasts"]
        and projected["rates"] == comp["rates"]
    )
    assert sum(r["state_tokens"] for r in tasks) == state_tokens
    assert (
        len(gens)
        == cost["local_confirmed_calls"]
        == 16 + sum(r["decisions"] for r in tasks)
        and sum(r["steps"] for r in tasks) == cost["formal_steps"]
    )
    for k in (
        "remote_model_requests",
        "purchased_compute_usd",
        "remote_api_usd",
        "judge_model_calls",
        "unconfirmed_dispatches",
    ):
        assert cost[k] == 0
    assert (
        read(R / "closure.json")["ALF4_started"] is False
        and read(R / "engineering_checks.json")["private_fixture_roundtrip"]
        == original["frozen_sha256"]
    )
    print(
        f"Verified {len(paths())} release entries, 162 historical episodes, {len(probes)} prefix decisions, {len(tasks)} first attempts, {cost['formal_steps']} formal actions, {len(gens)} local confirmations."
    )


def seal():
    print("Private publication checks:", privacy())
    check(False)
    target = R / "manifest.json"
    value = {"algorithm": "SHA256", "files": hashes()}
    if target.exists():
        assert read(target) == value
    else:
        target.write_bytes(
            (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
        )
    check()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("seal", "verify"))
    {"seal": seal, "verify": check}[p.parse_args().mode]()
