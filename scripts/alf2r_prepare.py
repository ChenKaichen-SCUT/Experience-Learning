"""Attest the archived studies and original sample before any new exposure."""

import subprocess
import sys
import time
from unittest.mock import patch
from alf0_model import attest, hermetic, listeners
from alf1_run import sealed
from alf1_replay import verify_history
from alf2r_common import (
    BASE,
    CASES,
    GUARDS,
    IMAGE,
    MIX,
    P,
    R,
    ROOT,
    W,
    W0,
    W1,
    W2,
    Worker,
    digest,
    filehash,
    jsonl,
    lines,
    now,
    read,
    save,
)
from alf2r_material import bind, learn_windows, t_pair, T_WINDOWS


def prepare():
    target = P / "source_import.lock.json"
    if target.exists():
        return
    hermetic()
    assert not listeners()
    t = time.perf_counter()
    start = now()
    for study in ("alf2_verify.py", "alf1_verify.py", "verify_alf0_release.py"):
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / study), "verify"], check=True
        )
    attest()
    for n in (
        "model.lock.json",
        "data.lock.json",
        "environment.lock.json",
        "prompts/actor.txt",
    ):
        assert filehash(P / n) == filehash(ROOT / "protocol/alf2" / n)
    assert (
        subprocess.check_output(
            ["docker", "image", "inspect", "--format", "{{.Id}}", IMAGE], text=True
        ).strip()
        == read(P / "environment.lock.json")["image_id"]
    )
    old = ROOT / "protocol/alf2"
    s = read(old / "sample_manifest.json")
    audit = read(old / "exposure_audit.json")
    selection = read(W2 / "selected/selected.json")
    assert (
        set(selection) == set(CASES)
        and not (W2 / "custodian").exists()
        and not (W / "custodian").exists()
    )
    assert (
        not read(old / "stage_stop.json")["formal_started"]
        and audit["known_games"] == 37
    )
    hfloor = {r["floor_cluster"] for r in selection.values()}
    assert len(hfloor) == 24 and not hfloor & set(audit["known_floors"])
    oldmap = [
        *read(W0 / "selected/selected.json").values(),
        *read(W1 / "selected/selected.json").values(),
    ]
    past = {r["game_sha256"] for r in oldmap}
    for c, r in selection.items():
        assert r["game_sha256"] not in past and r["path"] not in {
            a["path"] for a in oldmap
        }
        assert s["games"][c] == {k: v for k, v in r.items() if k != "path"}
        path = W2 / "selected/json_2.1.1/train" / r["path"]
        for n, key in (
            ("game.tw-pddl", "game_sha256"),
            ("initial_state.pddl", "initial_sha256"),
            ("traj_data.json", "metadata_sha256"),
        ):
            assert filehash(path.with_name(n)) == r[key]
    save(
        P / "inherited_sample.lock.json",
        dict(
            utc=now(),
            original={
                k: filehash(old / k)
                for k in (
                    "sample_manifest.json",
                    "stage_stop.json",
                    "exposure_audit.json",
                )
            },
            selected_sha256=filehash(W2 / "selected/selected.json"),
            games=s["games"],
            queue=s["queue"],
            paired_seed_digest=digest(s["paired_seeds"]),
            distinct_floors=24,
            prior_paths_excluded=37,
            prior_floor_overlap=[],
            selection_repeated=False,
            new_resets=0,
        ),
    )
    inventory = []
    with patch(
        "alf0_model.server_request", side_effect=AssertionError("archived model only")
    ):
        for row in sealed("main_seal"):
            inventory.append(verify_history(row))
    for c in (*MIX, *GUARDS):
        bind(c)
    save(W / "materials/learning_focus.json", learn_windows())
    refs = {c: t_pair(c, win)[1] for c, win in T_WINDOWS}
    save(P / "historical_example_windows.json", refs)
    original = ROOT / "reports/alf2/manifest.json"
    jsonl(R / "source_check.jsonl", inventory)
    smoke = read(W0 / "smoke/environment.json")
    with Worker("r0-smoke", smoke=True) as worker:
        for cmds, route in [
            (smoke["commands"], smoke["route"]),
            (["go to nonexistent receptacle 9999"] + ["look"] * 49, smoke["negative"]),
        ]:
            assert worker.call("reset", case="smoke") == route[0]
            for command, expected in zip(cmds, route[1:], strict=True):
                assert worker.call("step", command=command) == expected
    save(
        target,
        dict(
            utc=now(),
            begin=start,
            wall_s=time.perf_counter() - t,
            base=BASE,
            old_public_files=len(read(original)["files"]) + 1,
            old_release_manifest=filehash(original),
            legacy=read(ROOT / "reports/alf2/closure.json")["legacy_manifests"],
            natural_runs=len(inventory),
            cached_confirmations=sum(
                r["confirmed_cached_responses"] for r in inventory
            ),
            new_source_steps=0,
            source_selection=filehash(old / "source_selection.json"),
            source_event_bindings={
                c: filehash(W / "materials" / (c + ".json")) for c in (*MIX, *GUARDS)
            },
            focus_sha256=filehash(W / "materials/learning_focus.json"),
            smoke_steps=55,
            smoke_won=smoke["route"][-1]["won"],
            negative_won=smoke["negative"][-1]["won"],
            correction="D03: B08-r3 d010/d011 are the local lamp confirmation and rejection in a losing run. B08-r2 d010/d011 are rejection followed by ordinary look. Both actual sequences are included; no forced branch.",
        ),
    )


if __name__ == "__main__":
    prepare()
