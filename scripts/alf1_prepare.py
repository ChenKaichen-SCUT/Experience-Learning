"""Identity, exposure, deterministic train selection and admission. No formal generations."""

import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path
from unittest.mock import patch
import tempfile

from alf0_actor import initial, parse, settle
from alf0_model import (
    BASE_LOCK,
    SAMPLING,
    Technical,
    attest,
    generate,
    hermetic,
    listeners,
)
from alf1_common import (
    CASES,
    IMAGE,
    OLD,
    P,
    R,
    ROOT,
    W,
    Worker,
    digest,
    filehash,
    now,
    read,
    run_seed,
    save,
    schedule,
    sha,
    slot,
)
from alf1_server import hardware, server


def catalogs():
    dest = W / "prep/catalog.json"
    if not dest.exists():
        with Worker("catalog", "catalog") as e:
            save(dest, e.call("catalog"))
    assert (
        filehash(dest)
        == read(ROOT / "protocol/alf0/sample_manifest.json")["catalog_sha256"]
    )
    return read(dest)


def choose(rows, old):
    forbidden_paths = {v["path"] for v in old.values()}

    def sig(v):
        return (v["game_sha256"], v["metadata_sha256"])

    forbidden = {sig(v) for v in old.values()}
    seen = set()
    available = []
    excluded = Counter()
    for r in sorted(
        rows, key=lambda x: (sha(("ALF1-v1|train|" + x["path"]).encode()), x["path"])
    ):
        if r["path"] in forbidden_paths:
            excluded["known_paths"] += 1
        elif sig(r) in forbidden:
            excluded["known_content"] += 1
        elif sig(r) in seen:
            excluded["duplicate_game_and_metadata"] += 1
        else:
            seen.add(sig(r))
            available.append(dict(r, key=sha(("ALF1-v1|train|" + r["path"]).encode())))
    selected = {}
    for k in range(1, 7):
        group = [v for v in available if v["kind"] == k][:5]
        assert len(group) == 5
        selected.update({CASES[(k - 1) * 5 + i]: r for i, r in enumerate(group)})
    return selected, dict(excluded)


def prepare_sample():
    cat = catalogs()
    old = read(OLD / "selected/selected.json")
    assert set(old) == {"smoke", *(f"A{i:02}" for i in range(1, 7))}
    selected, ex = choose(cat["eligible"], old)
    assert len({r["game_sha256"] for r in selected.values()}) == 30
    out = W / "selected"
    for r in selected.values():
        for n, key in [
            ("game.tw-pddl", "game_sha256"),
            ("initial_state.pddl", "initial_sha256"),
            ("traj_data.json", "metadata_sha256"),
        ]:
            rel = Path("json_2.1.1/train") / Path(r["path"]).parent / n
            (out / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(OLD / "data" / rel, out / rel)
            assert filehash(out / rel) == r[key]
    shutil.copytree(OLD / "data/logic", out / "logic", dirs_exist_ok=True)
    save(out / "selected.json", selected)
    public = {}
    for case, r in selected.items():
        with Worker("sample-" + case) as e:
            ob = e.call("reset", case=case)
            save(W / "prep/resets" / (case + ".json"), ob)
            layout = r["path"].split("/")[0]
            public[case] = {k: v for k, v in r.items() if k != "path"}
            public[case].update(
                floor_cluster=sha(("floor|" + layout.rsplit("-", 1)[-1]).encode())[:12],
                task_layout_cluster=sha(("layout|" + layout).encode())[:12],
                observation_sha256=sha(ob["observation"].encode()),
                reset_sha256=digest(ob),
            )
    slots = []
    used = set()
    for name in schedule():
        s = slot(name)
        generated = [
            run_seed(s["namespace"], d)["actual"] for d in [None, *range(1, 51)]
        ]
        assert len(set(generated)) == 51 and not used.intersection(generated)
        used.update(generated)
        slots.append({**s, "run_seed": generated[0], "decision_seeds": generated[1:]})
    save(
        P / "sample_manifest.json",
        dict(
            split="train",
            queue=slots,
            games=public,
            world_seed=1729,
            path_salt="ALF1-v1|train|",
            catalog_sha256=filehash(W / "prep/catalog.json"),
            seed_collisions=0,
        ),
    )
    save(
        P / "exposure_audit.json",
        dict(
            known_ALF0=list(old),
            exclusions=ex,
            source="ALF0 selected mapping, episode directories and smoke journal; no other project ALFWorld run directories before ALF1",
            old_run_count=len(list((OLD / "episodes").glob("*/result.json"))),
            eligible=len(cat["eligible"]),
            raw=cat["raw"],
            official_exclusions=cat["excluded"],
            per_kind=dict(Counter(r["kind"] for r in cat["eligible"])),
            cross_kind_duplicate_signatures=sum(
                len({r["kind"] for r in rs}) > 1
                for rs in grouped_signatures(cat["eligible"]).values()
            ),
            unique_floors=len({v["floor_cluster"] for v in public.values()}),
            exact_game_meta_distinct=30,
            pretraining_exposure="unknown",
            heldout="No Seen/Unseen enumeration, game reads or evaluation in ALF1. ALF0 extracted upstream archives including archived split directories.",
        ),
    )
    print("selected", len(selected), flush=True)


def grouped_signatures(rows):
    from collections import defaultdict

    groups = defaultdict(list)
    for r in rows:
        groups[r["game_sha256"], r["metadata_sha256"]].append(r)
    return groups


def admission():
    if (R / "preflight.json").exists():
        return
    hermetic()
    assert not listeners()
    subprocess.run(
        [sys.executable, "scripts/verify_alf0_release.py", "verify"], check=True
    )
    lock = attest()
    model = read(P / "model.lock.json")
    assert (
        filehash(BASE_LOCK) == model["all_binaries_lock"]
        and model["sampling"] == SAMPLING
    )
    for n in (
        "model.lock.json",
        "environment.lock.json",
        "data.lock.json",
        "prompt.txt",
    ):
        assert filehash(P / n) == filehash(ROOT / "protocol/alf0" / n)
    env = read(P / "environment.lock.json")
    assert (
        subprocess.check_output(
            ["docker", "image", "inspect", "--format", "{{.Id}}", IMAGE], text=True
        ).strip()
        == env["image_id"]
    )
    pkgs = subprocess.check_output(
        ["docker", "run", "--rm", "--network", "none", IMAGE, "pip", "freeze"],
        text=True,
    ).splitlines()
    assert [
        "alfworld==0.5.0" if p.startswith("alfworld @") else p for p in pkgs
    ] == env["packages"]
    assert lock["model"]["artifacts"][0]["sha256"] == model["weight_sha256"]
    for a in read(P / "data.lock.json")["archives"]:
        assert filehash(OLD / "archives" / a["url"].rsplit("/", 1)[-1]) == a["sha256"]
    for n, h in read(P / "data.lock.json")["logic"].items():
        assert filehash(OLD / "data/logic" / n) == h
    old_seal = read(OLD / "seal.json")["runs"]
    for run, h in old_seal.items():
        dest = OLD / "episodes" / run
        assert filehash(dest / "result.json") == h
        assert read(dest / "result.json")["source_hashes"] == [
            filehash(f) for f in sorted(dest.glob("d*.event.json"))
        ]
    smoke = read(OLD / "smoke/environment.json")
    with Worker("smoke-verify", "smoke") as e:
        for commands, route in [
            (smoke["commands"], smoke["route"]),
            (["go to nonexistent receptacle 9999"] + ["look"] * 49, smoke["negative"]),
        ]:
            assert e.call("reset", case="smoke") == route[0]
            for command, after in zip(commands, route[1:], strict=True):
                assert e.call("step", command=command) == after
        assert e.call("reset", case="smoke") == smoke["route"][0]
    assert settle(smoke["route"][-1], 50, 50, "action") == "won"
    base = hardware()
    with server("engineering", model["layers"], model["context"]) as placement:
        assert (
            placement["args"][3:] == model["argv"]
            and placement["defaults"] == model["defaults"]
        )
        wire = initial(smoke["route"][0])
        ident = "smoke"
        actual = run_seed("engineering")["actual"]
        folder = W / "prep/http"
        res, meta = generate(folder, ident, wire, actual, model["context"])
        assert parse(res["choices"][0])[0] == "action" and not res["choices"][0][
            "message"
        ].get("reasoning_content")
        with patch(
            "alf0_model.server_request", side_effect=AssertionError("network forbidden")
        ):
            assert generate(folder, ident, wire, actual, model["context"]) == (
                res,
                meta,
            )
            with tempfile.TemporaryDirectory(dir=W / "prep") as td:
                save(Path(td) / "x.dispatch.json", {"injected": True})
                try:
                    generate(Path(td), "x", wire, actual, model["context"])
                except Technical as err:
                    assert str(err) == "uncertain_model_dispatch"
                else:
                    raise AssertionError("in-doubt request resampled")
    save(
        R / "preflight.json",
        dict(
            utc=now(),
            baseline=base,
            inherited_episodes=len(old_seal),
            old_manifest=filehash(ROOT / "reports/alf0/manifest.json"),
            positive_steps=len(smoke["commands"]),
            negative_steps=50,
            official_negative_won=smoke["negative"][-1]["won"],
            equal_repeated_reset=True,
            model_request_count=1,
            engineering_request_hash=meta["request_sha256"],
            engineering_response_hash=meta["response_sha256"],
            offload=placement["offloaded"],
            context=placement["context"],
            argv_defaults_template_verified=True,
            verified_packages=len(pkgs),
            cached_response_reused_offline=True,
            uncertain_dispatch_not_resampled=True,
            remote_model_requests=0,
            old_private_integrity_verified=True,
            no_retriever=not listeners(),
        ),
    )
    print("engineering preflight passed", flush=True)


if __name__ == "__main__":
    {"sample": prepare_sample, "preflight": admission}[sys.argv[1]]()
