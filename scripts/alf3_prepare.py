"""Attest prior releases and select the new train holdout without exposing it to actors."""

import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import networkx as nx
from alf0_model import attest as verify_model, hermetic, listeners
from alf2_prepare import clusters, initial_identity
from alf3_common import (
    A,
    ARMS,
    BASE,
    CASES,
    GUIDE,
    IMAGE,
    P,
    R,
    ROOT,
    W,
    W0,
    W1,
    W2,
    WR,
    Worker,
    filehash,
    jsonl,
    now,
    read,
    sample_seed,
    save,
    schedule,
    sha,
    system,
)
from experiment_runtime.scheduler import publish_bytes


def attest():
    if (P / "sources.lock.json").exists():
        return
    start = time.perf_counter()
    hermetic()
    assert not listeners()
    old = ROOT / "protocol/alf2_r"
    for name in ("model.lock.json", "environment.lock.json", "data.lock.json"):
        publish_bytes(P / name, (old / name).read_bytes())
    publish_bytes(ROOT / "docs/alf3" / GUIDE, (ROOT / GUIDE).read_bytes())
    publish_bytes(
        ROOT / "docs/alf3/.gitattributes",
        (GUIDE + " -text whitespace=-blank-at-eol,-blank-at-eof\n").encode(),
    )
    if not (W / "system/begin.json").exists():
        save(W / "system/begin.json", {"utc": now()})
    for script in ("alf2r_verify", "alf2_verify", "alf1_verify", "verify_alf0_release"):
        args = [] if script == "verify_alf0_release" else ["-I"]
        subprocess.run(
            [sys.executable, *args, str(ROOT / "scripts" / (script + ".py")), "verify"],
            check=True,
        )
    verify_model()
    assert (
        subprocess.check_output(
            ["docker", "image", "inspect", "--format", "{{.Id}}", IMAGE], text=True
        ).strip()
        == read(P / "environment.lock.json")["image_id"]
    )
    evidence = read(old / "asset_freeze.json")
    t = evidence["assets"]["T"]
    assert (
        len(t["refs"]) == 8
        and t["tokens"] == 291
        and filehash(WR / "assets/T.md")
        == t["sha256"]
        == "14571976a21e72f6d26f9d89ee8ee3c8fafc38b80ac1be48b0baba7e9dd95f11"
    )
    assert len((WR / "assets/T.md").read_text(encoding="utf8")) == 933
    for i in t["refs"]:
        assert (
            filehash(W1 / "episodes" / i["run"] / f"d{i['d']:03}.event.json")
            == i["file"]
        )
    hashes = {a: sha(system(a).encode()) for a in ARMS}
    assert (
        hashes["S"] == hashes["O"] == evidence["systems"]["O"]
        and hashes["ST"] == hashes["T"] == evidence["systems"]["T"]
    )
    save(
        A / "history.lock.json",
        dict(
            source_commit=BASE,
            source="protocol/alf2_r/asset_freeze.json",
            body_sha256=t["sha256"],
            tokens=291,
            characters=933,
            refs=t["refs"],
            system_sha256=hashes,
        ),
    )
    smoke = read(W0 / "smoke/environment.json")
    with Worker("old-smoke", "smoke") as worker:
        for cmds, route in [
            (smoke["commands"], smoke["route"]),
            (["go to nonexistent receptacle 9999"] + ["look"] * 49, smoke["negative"]),
        ]:
            assert worker.call("reset", case="smoke") == route[0]
            for cmd, after in zip(cmds, route[1:], strict=True):
                assert worker.call("step", command=cmd) == after
    save(
        P / "sources.lock.json",
        dict(
            utc=now(),
            base=BASE,
            legacy_manifests={
                n: filehash(ROOT / "reports" / n / "manifest.json")
                for n in ("alf0", "alf1", "alf2", "alf2_r")
            },
            image=IMAGE,
            model_attested=True,
            smoke_steps=55,
            smoke_won=smoke["route"][-1]["won"],
            negative_won=smoke["negative"][-1]["won"],
            history=filehash(A / "history.lock.json"),
            wall_s=time.perf_counter() - start,
            smoke_model_calls=0,
        ),
    )


def allocation(pool, oldfloors, tier):
    # Each layout belongs to one family and one floor. Its first hash-ranked game dominates its alternatives.
    graph = nx.DiGraph()
    best = {}
    ranks = {r["key"]: i for i, r in enumerate(pool)}
    for r in pool:
        if tier < 3 and r["floor_cluster"] in oldfloors:
            continue
        best.setdefault(r["task_layout_cluster"], r)
    for k in range(1, 7):
        graph.add_edge("s", ("k", k), capacity=4, weight=0)
    for layout, r in best.items():
        floor = r["floor_cluster"]
        graph.add_edge(
            ("k", r["kind"]), ("l", layout), capacity=1, weight=ranks[r["key"]]
        )
        graph.add_edge(("l", layout), ("f", floor), capacity=1, weight=0)
    penalty = 24 * (len(pool) + 1)
    for floor in sorted({r["floor_cluster"] for r in best.values()}):
        old_cost = 25 * penalty if floor in oldfloors else 0
        graph.add_edge(("f", floor), "t", capacity=1, weight=old_cost)
        if tier >= 2:
            graph.add_edge(
                ("f", floor), ("extra", floor), capacity=23, weight=old_cost + penalty
            )
            graph.add_edge(("extra", floor), "t", capacity=23, weight=0)
    if "t" not in graph:
        return [], {}
    f = nx.max_flow_min_cost(graph, "s", "t")
    picked = [r for l, r in best.items() if f[("k", r["kind"])][("l", l)]]
    return picked, {
        "tier": tier,
        "eligible_layouts_by_family": dict(Counter(r["kind"] for r in best.values())),
        "maximum_assignable": len(picked),
        "flow_cost": nx.cost_of_flow(graph, f),
    }


def sample():
    if (P / "sample_manifest.json").exists():
        return
    start = time.perf_counter()
    cat = W1 / "prep/catalog.json"
    assert (
        filehash(cat)
        == "39ae675b234e9d07b4a6078f10c888944fe95add8c917a5b048b7ad083bcdf88"
    )
    raw = read(cat)["eligible"]
    maps = [read(f / "selected/selected.json") for f in (W0, W1, W2)]
    known = {k: r for m in maps for k, r in m.items()}
    opened = {
        d.parent.name.split("-")[0]
        for f in (W0, W1, W2, WR)
        for d in (f / "episodes").glob("*/reset.json")
    }
    assert opened <= known.keys() and len(known) == 61 and len(raw) == 3553
    assert (
        filehash(W2 / "selected/selected.json")
        == read(ROOT / "protocol/alf2_r/inherited_sample.lock.json")["selected_sha256"]
    )
    oldpath = {r["path"] for r in known.values()}
    oldgame = {r["game_sha256"] for r in known.values()}
    oldsigs = {(r["game_sha256"], r["metadata_sha256"]) for r in known.values()}
    oldstate = {initial_identity(r) for r in known.values()}
    oldfloor, oldlayout = map(set, zip(*(clusters(r) for r in known.values())))
    pool = []
    excluded = Counter()
    seen_g = set()
    seen_s = set()
    order = sorted(
        [(sha(("ALF3-v1|holdout|" + r["path"]).encode()), r["path"], r) for r in raw],
        key=lambda x: x[:2],
    )
    for key, path, r in order:
        floor, layout = clusters(r)
        gh = r["game_sha256"]
        reason = None
        if path in oldpath:
            reason = "historical_path"
        elif gh in oldgame or (gh, r["metadata_sha256"]) in oldsigs:
            reason = "historical_content"
        elif layout in oldlayout:
            reason = "historical_task_layout"
        elif gh in seen_g:
            reason = "duplicate_game"
        else:
            sig = initial_identity(r)
            if sig in oldstate or sig in seen_s:
                reason = "duplicate_initial_task"
        if reason:
            excluded[reason] += 1
            continue
        seen_g.add(gh)
        seen_s.add(sig)
        pool.append(
            dict(
                r,
                key=key,
                floor_cluster=floor,
                task_layout_cluster=layout,
                initial_goal_fingerprint=sig,
            )
        )
    tried = []
    for tier in (1, 2, 3):
        selected, proof = allocation(pool, oldfloor, tier)
        tried.append(proof)
        if len(selected) == 24:
            break
    assert len(selected) == 24, "train pool cannot fill preregistered quotas"
    selected.sort(key=lambda r: (r["kind"], r["key"], r["path"]))
    mapping = dict(zip(CASES, selected, strict=True))
    assert all(r["kind"] == i // 4 + 1 for i, r in enumerate(selected))
    out = W / "selected"
    for r in selected:
        for name, k in [
            ("game.tw-pddl", "game_sha256"),
            ("traj_data.json", "metadata_sha256"),
            ("initial_state.pddl", "initial_sha256"),
        ]:
            rel = Path("json_2.1.1/train") / Path(r["path"]).with_name(name)
            publish_bytes(out / rel, (W0 / "data" / rel).read_bytes())
            assert filehash(out / rel) == r[k]
    shutil.copytree(W0 / "data/logic", out / "logic", dirs_exist_ok=True)
    save(out / "selected.json", mapping)
    seeds = {c: [sample_seed("eval", c, d) for d in range(1, 51)] for c in CASES}
    assert len({s["actual"] for v in seeds.values() for s in v}) == 1200
    save(
        P / "exposure_audit.json",
        dict(
            eligible=len(raw),
            known_games=len(known),
            known_floors=len(oldfloor),
            observed_episode_aliases=len(opened),
            archived_maps=[
                filehash(f / "selected/selected.json") for f in (W0, W1, W2)
            ],
            known_floor_hashes=sorted(oldfloor),
            exclusions=dict(excluded),
            strict_candidate_games=len(pool),
            tier=tier,
            flow=tried,
            distinct_floors=len({r["floor_cluster"] for r in selected}),
            old_floor_overlap=sorted(oldfloor & {r["floor_cluster"] for r in selected}),
            layout_unique=len({r["task_layout_cluster"] for r in selected}),
            selected_mapping_sha256=filehash(out / "selected.json"),
            new_resets=0,
            official_validation_opened=False,
            pretraining_exposure="unknown",
            wall_s=time.perf_counter() - start,
        ),
    )
    save(
        P / "sample_manifest.json",
        dict(
            utc=now(),
            split="official train",
            catalog_sha256=filehash(cat),
            ranking="ALF3-v1|holdout|",
            games={
                c: {k: v for k, v in r.items() if k != "path"}
                for c, r in mapping.items()
            },
            paired_seeds=seeds,
            queue=schedule(),
        ),
    )
    jsonl(R / "planned_slots.jsonl", schedule())


if __name__ == "__main__":
    {"attest": attest, "sample": sample}[sys.argv[1]]()
