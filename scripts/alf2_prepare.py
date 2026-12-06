"""Read-only source reconstruction and independent train sample custody."""

import re
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from unittest.mock import patch

from alf0_actor import FORMAT
from alf0_model import attest, hermetic, listeners
from alf1_replay import verify_history
from alf1_run import sealed
from alf2_common import (
    BASE,
    CASES,
    GUIDE,
    GUARDS,
    IMAGE,
    MIX,
    P,
    R,
    ROOT,
    W,
    W0,
    W1,
    Worker,
    actual,
    base_prompt,
    digest,
    events,
    filehash,
    jsonl,
    lines,
    now,
    queue,
    read,
    save,
    sha,
)
from alf2_recovery import checkpoints


def ordinary(run):
    folder = W1 / "episodes" / run
    trace = events(folder)
    reset = read(folder / "reset.json")["observation"]
    route = [dict(id=run + ":reset", observation=reset)]
    for e in trace:
        reply = (
            e["after"]["observation"]
            if e["kind"] == "action"
            else FORMAT
            if e["kind"] == "format"
            else ""
        )
        route.append(dict(id=run + ":" + e["id"], actor=e["raw"], feedback=reply))
    return route


def import_sources():
    if (P / "source_import.lock.json").exists():
        return
    t = time.perf_counter()
    begin = now()
    src = sealed("main_seal")
    reports = ROOT / "reports/alf1"
    pub = {r["run"]: r for r in lines(reports / "task_results.jsonl")}
    es = defaultdict(list)
    for e in lines(reports / "behavior_events.redacted.jsonl"):
        if e["phase"] in {"core", "reserve"}:
            es[e["run"]].append(e)
    assert len(src) == len(es) == 90
    inventory = []
    grouping = defaultdict(list)
    old_checkpoints = []
    with patch(
        "alf0_model.server_request",
        side_effect=AssertionError("source transfer disabled"),
    ):
        for r in src:
            run, c = r["run"], r["case"]
            v = verify_history(r)
            assert (
                v["real_environment"] is False
                and v["confirmed_cached_responses"] == r["decisions"]
            )
            k = r["kind"]
            z = es[run]
            full = False
            if r["status"] == "won":
                goals = {s for e in z for s in e["goal_events"]}
                full = "target_pickup" in goals and (
                    ("lamp_used_while_holding_target" in goals)
                    if k == 2
                    else sum(e["distinct_target_delivered"] for e in z) >= 2
                    if k == 6
                    else (
                        "target_placed_in_requested_destination" in goals
                        and (k not in (3, 4, 5) or "required_processing" in goals)
                    )
                )
            inv = dict(
                run=run,
                case=c,
                kind=k,
                repeat=r["repeat"],
                status=r["status"],
                steps=r["steps"],
                decisions=r["decisions"],
                full_observed_win=full,
                result_sha256=v["result_sha256"],
                reset_sha256=v["reset_sha256"],
                end_chain=v["end_chain"],
                actor_messages_verified=v["confirmed_cached_responses"],
                ordinary_sha256=digest(ordinary(run)),
            )
            inventory.append(inv)
            grouping[c].append(inv)
            old_checkpoints.extend(checkpoints(z))
    sel = {}
    for c, rs in sorted(grouping.items()):
        ws = sorted(
            [r for r in rs if r["full_observed_win"]],
            key=lambda x: (x["decisions"], x["steps"], x["repeat"]),
        )
        fs = [r["run"] for r in rs if r["status"] != "won"]
        cat = (
            "abnormal"
            if c == "B13"
            else "mixed"
            if ws and fs
            else "guard"
            if ws
            else "all_fail"
        )
        sel[c] = dict(
            category=cat,
            reference=ws[0]["run"] if ws and cat != "abnormal" else None,
            failures=fs,
            all_runs=[r["run"] for r in rs],
            all_wins=[r["run"] for r in rs if r["status"] == "won"],
            initial_risk=c in {"B13", "B20"},
        )
    assert tuple(c for c in sel if sel[c]["category"] == "mixed") == MIX
    assert tuple(c for c in sel if sel[c]["category"] == "guard") == GUARDS
    assert (
        sum(len(sel[c]["failures"]) for c in MIX) == 13
        and sum(len(sel[c]["all_wins"]) for c in MIX) == 11
    )
    assert sum(v["category"] == "all_fail" for v in sel.values()) == 16
    for c in (*MIX, *GUARDS):
        spec = sel[c]
        runs = spec["all_runs"] if c in MIX else [spec["reference"]]
        save(
            W / "imports" / (c + ".json"),
            [
                dict(
                    run=s,
                    status=pub[s]["status"],
                    decisions=pub[s]["decisions"],
                    steps=pub[s]["steps"],
                    reference=(s == spec["reference"]),
                    timeline=ordinary(s),
                )
                for s in runs
            ],
        )
    jsonl(R / "source_inventory.jsonl", inventory)
    pairs = [
        dict(case=c, win=sel[c]["reference"], failure=f)
        for c in MIX
        for f in sel[c]["failures"]
    ]
    save(
        P / "source_selection.json",
        dict(
            cases=sel,
            pairs=pairs,
            guard_ids=GUARDS,
            packets={
                c: filehash(W / "imports" / (c + ".json")) for c in (*MIX, *GUARDS)
            },
        ),
    )
    source_files = {}
    for name in (
        "summary.md",
        "qualitative_cases.md",
        "case_catalog.md",
        "next_direction.md",
        "task_results.jsonl",
        "per_game.jsonl",
        "pair_results.jsonl",
        "case_packets.jsonl",
        "behavior_events.redacted.jsonl",
        "behavior_summary.json",
        "learning_opportunities.jsonl",
        "menu_pairs.jsonl",
        "prefix_interventions.jsonl",
        "goal_audit.json",
        "replay_verification.json",
        "cost_summary.json",
        "runtime_metrics.json",
        "manifest.json",
        "closure.json",
    ):
        path = reports / name
        data = path.read_bytes()
        if name.endswith(".jsonl"):
            assert all(isinstance(obj, dict) for obj in lines(path))
        else:
            if name.endswith(".json"):
                read(path)
            else:
                assert data.decode("utf8").strip()
        source_files[name] = filehash(path)
    save(
        P / "source_import.lock.json",
        dict(
            utc=now(),
            start=begin,
            wall_s=time.perf_counter() - t,
            base=BASE,
            alf1_report_hashes=source_files,
            alf1_main=filehash(ROOT / "protocol/alf1/main_seal.json"),
            alf0_manifest=filehash(ROOT / "reports/alf0/manifest.json"),
            imported=90,
            new_source_env_steps=0,
            new_source_generations=0,
            model_receipts=sum(r["actor_messages_verified"] for r in inventory),
            recalculated={
                tag: dict(
                    all=sum(o["type"] == tag for o in old_checkpoints),
                    uncensored=sum(
                        o["type"] == tag and not o["censored"] for o in old_checkpoints
                    ),
                )
                for tag in ("R1", "R3", "S3")
            },
        ),
    )


def clusters(r):
    layout = r["path"].split("/")[0]
    return sha(("floor|" + layout.rsplit("-", 1)[-1]).encode())[:12], sha(
        ("layout|" + layout).encode()
    )[:12]


def initial_identity(r):
    raw = (
        (W0 / "data/json_2.1.1/train" / Path(r["path"]).with_name("initial_state.pddl"))
        .read_text(encoding="utf8")
        .lower()
    )
    # Hash initial facts and task signature only. Do not parse solutions or expose observations.
    clean = re.sub(r";[^\n]*", "", raw)
    state = clean.split("(:init", 1)[-1].split("(:goal", 1)[0]
    facts = sorted(" ".join(s.split()) for s in re.findall(r"\(([^()]+)\)", state))
    assert facts
    return digest([r["path"].split("/")[0].rsplit("-", 1)[0].lower(), facts])


def select():
    if (P / "sample_manifest.json").exists():
        return
    t = time.perf_counter()
    cat = W1 / "prep/catalog.json"
    assert (
        filehash(cat)
        == read(ROOT / "protocol/alf1/sample_manifest.json")["catalog_sha256"]
    )
    rows = read(cat)["eligible"]
    old = [
        *read(W0 / "selected/selected.json").values(),
        *read(W1 / "selected/selected.json").values(),
    ]
    assert len({r["path"] for r in old}) == 37 and len(rows) == 3553
    forbidden = {r["path"] for r in old}
    old_games = {r["game_sha256"] for r in old}
    old_sigs = {(r["game_sha256"], r["metadata_sha256"]) for r in old}
    old_states = {initial_identity(r) for r in old}
    old_floor, old_layout = map(set, zip(*(clusters(r) for r in old)))
    pool = defaultdict(list)
    excluded = Counter()
    seen_game = set()
    seen_signature = set()
    seen_state = set()
    for r in sorted(
        rows, key=lambda x: (sha(("ALF2-v1|holdout|" + x["path"]).encode()), x["path"])
    ):
        floor, layout = clusters(r)
        sig = (r["game_sha256"], r["metadata_sha256"])
        if r["path"] in forbidden:
            reason = "known_path"
        elif r["game_sha256"] in old_games or sig in old_sigs:
            reason = "known_game_content"
        elif layout in old_layout:
            reason = "historical_task_layout"
        elif sig in seen_signature or r["game_sha256"] in seen_game:
            reason = "duplicate_content"
        else:
            state = initial_identity(r)
            reason = (
                "same_initial_and_goal"
                if state in old_states or state in seen_state
                else None
            )
        if reason:
            excluded[reason] += 1
            continue
        seen_state.add(state)
        seen_game.add(r["game_sha256"])
        seen_signature.add(sig)
        pool[r["kind"]].append(
            dict(
                r,
                key=sha(("ALF2-v1|holdout|" + r["path"]).encode()),
                floor_cluster=floor,
                task_layout_cluster=layout,
                initial_goal_fingerprint=state,
            )
        )
    order = [k for j in range(4) for k in range(1, 7)]

    def pick(level):
        def visit(i, floors, layouts, taken):
            if i == 24:
                return taken
            k = order[i]
            tried = set()
            for r in pool[k]:
                f, l = r["floor_cluster"], r["task_layout_cluster"]
                if (
                    l in layouts
                    or (level < 2 and f in old_floor)
                    or (level == 0 and (f in floors or f in tried))
                ):
                    continue
                if level == 0:
                    tried.add(f)
                result = visit(i + 1, floors | {f}, layouts | {l}, [*taken, r])
                if result:
                    return result
            return None

        return visit(0, set(), set(), [])

    for level in range(3):
        selected = pick(level)
        if selected:
            break
    assert selected and len(selected) == 24
    mapping = {}
    for k in range(1, 7):
        group = [r for r in selected if r["kind"] == k]
        mapping.update({CASES[(k - 1) * 4 + j]: r for j, r in enumerate(group)})
    out = W / "selected"
    for r in mapping.values():
        for n, key in (
            ("game.tw-pddl", "game_sha256"),
            ("traj_data.json", "metadata_sha256"),
            ("initial_state.pddl", "initial_sha256"),
        ):
            rel = Path("json_2.1.1/train") / Path(r["path"]).with_name(n)
            (out / rel).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(W0 / "data" / rel, out / rel)
            assert filehash(out / rel) == r[key]
    shutil.copytree(W0 / "data/logic", out / "logic", dirs_exist_ok=True)
    save(out / "selected.json", mapping)
    values = {c: [actual("eval|" + c, d) for d in range(1, 51)] for c in CASES}
    assert len({v["actual"] for arr in values.values() for v in arr}) == 1200
    save(
        P / "sample_manifest.json",
        dict(
            split="train",
            utc=now(),
            salt="ALF2-v1|holdout|",
            world_seed=1729,
            games={
                c: {k: v for k, v in r.items() if k != "path"}
                for c, r in mapping.items()
            },
            queue=queue(),
            paired_seeds=values,
            probe_seeds={
                c: [actual("probe|" + c, d)["actual"] for d in range(1, 51)]
                for c in CASES
            },
        ),
    )
    save(
        P / "exposure_audit.json",
        dict(
            eligible=len(rows),
            catalog_sha256=filehash(cat),
            known_games=len(old),
            known_floors=sorted(old_floor),
            historical_identifiers=[
                dict(
                    game=r["game_sha256"],
                    meta=r["metadata_sha256"],
                    path_sha256=sha(r["path"].encode()),
                    initial_goal=initial_identity(r),
                )
                for r in old
            ],
            exclusions=dict(excluded),
            layout_tier=level,
            distinct_new_floors=len({r["floor_cluster"] for r in selected}),
            overlapping_floors=sorted(
                old_floor & {r["floor_cluster"] for r in selected}
            ),
            new_resets_before_asset_freeze=0,
            official_heldout_access=False,
            wall_s=time.perf_counter() - t,
        ),
    )


def preflight():
    if (R / "preflight.json").exists():
        return
    hermetic()
    t = time.perf_counter()
    assert not listeners()
    attest()
    for name in ("data.lock.json", "model.lock.json", "environment.lock.json"):
        assert filehash(P / name) == filehash(ROOT / "protocol/alf1" / name)
    assert filehash(P / "prompts/actor.txt") == filehash(
        ROOT / "protocol/alf0/prompt.txt"
    )
    assert (
        subprocess.check_output(
            ["docker", "image", "inspect", "--format", "{{.Id}}", IMAGE], text=True
        ).strip()
        == read(P / "environment.lock.json")["image_id"]
    )
    for script in ("verify_alf0_release.py", "alf1_verify.py"):
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / script), "verify"], check=True
        )
    data = read(W0 / "smoke/environment.json")
    with Worker("smoke", True) as e:
        for commands, route in [
            (data["commands"], data["route"]),
            (["go to nonexistent receptacle 9999"] + ["look"] * 49, data["negative"]),
        ]:
            assert e.call("reset", case="smoke") == route[0]
            for cmd, after in zip(commands, route[1:], strict=True):
                assert e.call("step", command=cmd) == after
    save(
        R / "preflight.json",
        dict(
            utc=now(),
            base=BASE,
            smoke_positive=len(data["commands"]),
            smoke_negative=50,
            won=data["route"][-1]["won"],
            negative_won=data["negative"][-1]["won"],
            image_attested=True,
            weights_and_binaries_attested=True,
            local_generations=0,
            wall_s=time.perf_counter() - t,
        ),
    )


if __name__ == "__main__":
    {"import-sources": import_sources, "sample": select, "preflight": preflight}[
        sys.argv[1]
    ]()
