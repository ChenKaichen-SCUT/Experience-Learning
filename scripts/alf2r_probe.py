"""Matched, one-action probes only at preregistered, already-reviewed historical prefixes."""

import sys
import time
from collections import defaultdict
from unittest.mock import patch
from alf0_actor import advance
from alf0_model import hermetic
from alf0_run import replay
from alf1_common import seal
from alf1_metrics import command_objects, matches
from analyze_alf0 import feedback, labeled
from alf2r_common import (
    ROOT,
    W2,
    P,
    R,
    W,
    Worker,
    digest,
    events,
    exclusive,
    filehash,
    initial_wire,
    jsonl,
    lines,
    now,
    read,
    save,
)
from alf2_recovery import probe_choices
from alf2r_run import decide, verify_assets
from alf2r_local import serving
from alf2r_replay import verify_turn


def gate():
    assert (
        (P / "main_seal.json").exists()
        and (R / "replay_verification.json").exists()
        and (R / "qualitative_cases.md").exists()
    )
    checkpoints = defaultdict(list)
    for e in lines(R / "recovery_events.redacted.jsonl"):
        checkpoints[e["run"]].append(e)
    floors = {
        k: v["floor_cluster"]
        for k, v in read(ROOT / "protocol/alf2/sample_manifest.json")["games"].items()
    }
    choices = (
        []
        if "L" not in read(P / "asset_freeze.json")["arms"]
        else probe_choices(lines(R / "task_results.jsonl"), checkpoints, floors)
    )
    dest = P / "diagnostic_gate.json"
    if not dest.exists():
        save(
            dest,
            dict(
                utc=now(),
                selected=choices,
                main_sha256=filehash(P / "main_seal.json"),
                n_max=6,
                reason="preregistered earliest eligible checkpoints"
                if choices
                else "no eligible distinct-floor discordant checkpoint",
            ),
        )
    assert read(dest)["selected"] == choices
    return choices


def main():
    hermetic()
    verify_assets()
    with exclusive():
        choices = gate()
        rows = []
        lookup = read(W2 / "selected/selected.json")
        for s in choices:
            case = s["case"]
            n = s["prefix_decisions"]
            base = read(W / "custodian" / (case + ".json"))
            hist = events(W / "episodes" / s["source"])[:n]
            assert len(hist) == n < 50
            labels = read(W / "audit/entity-map.json")[case]
            for arm in read(P / "asset_freeze.json")["arms"]:
                run = case + "-probe-" + arm
                dest = W / "probes" / run
                started = time.perf_counter()
                if (dest / "result.json").exists():
                    rows.append(read(dest / "result.json"))
                    continue
                wire = initial_wire(base, arm)
                for e in hist:
                    wire = advance(wire, e["raw"], e["kind"], e["after"])
                prev = digest(hist[-1])
                steps = hist[-1]["steps"]
                assets = filehash(P / "asset_freeze.json")
                with Worker(run) as env, serving(run):
                    cur = replay(env, case, base, hist)
                    prior = cur
                    if events(dest):
                        e = events(dest)[0]
                    else:
                        e = decide(
                            dest,
                            run,
                            wire,
                            cur,
                            n + 1,
                            "probe|" + case,
                            steps,
                            prev,
                            env,
                            assets,
                        )
                with (
                    Worker("verify-" + run) as env,
                    patch(
                        "alf0_model.server_request",
                        side_effect=AssertionError("probe replay"),
                    ),
                ):
                    cur = replay(env, case, base, hist)
                    verify_turn(
                        dest, e, wire, cur, prev, n + 1, "probe|" + case, env, steps
                    )
                seen = set(command_objects(base["observation"]))
                for h in hist:
                    seen.update(command_objects(h["after"]["observation"]))
                after = e["after"]
                cmd = e["command"]
                snt = e["kind"] == "action"
                obs = feedback(after["observation"]) if snt else e["kind"]
                target, receiver = (
                    lookup[case]["path"].split("/")[0].lower().split("-")[1:4:2]
                )
                objects = command_objects(cmd) + [None, None]
                actual_obj = objects[0]
                visible = set(command_objects(after["observation"]))
                target_obj = matches(actual_obj, target) and actual_obj in visible
                rec = dict(
                    **s,
                    run=run,
                    arm=arm,
                    decision=n + 1,
                    action=labeled(cmd, labels),
                    kind=e["kind"],
                    listed=e["admissible_before"],
                    accepted=snt and after["observation"].strip() != "Nothing happens.",
                    feedback=obs,
                    new_visible_entities=len(visible - seen) if snt else 0,
                    target_pickup=bool(target_obj and obs == "take"),
                    processing=bool(target_obj and obs in ("heat", "cool", "clean")),
                    placement=bool(
                        target_obj and obs == "place" and matches(objects[1], receiver)
                    ),
                    official_won=after["won"],
                    same_ordinary_history=digest(wire[1:]),
                    before=digest(prior),
                    after=digest(after),
                    seed=e["seed"],
                    request_sha256=e["request_sha256"],
                    response_sha256=e["response_sha256"],
                    receipt=digest(e),
                    prefix_source_hash=prev,
                    original_state_replay_verified=True,
                    seconds=time.perf_counter() - started,
                )
                save(dest / "result.json", rec)
                rows.append(rec)
        jsonl(R / "prefix_probes.jsonl", rows)
        seal(
            P / "diagnostic_seal.json",
            {r["run"]: W / "probes" / r["run"] / "result.json" for r in rows},
        )


if __name__ == "__main__":
    main()
