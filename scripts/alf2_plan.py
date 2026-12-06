"""Prospective locks: source custody, prompts, execution, scoring and analysis decisions."""

import sys
from alf2_common import (
    BASE,
    GUIDE,
    P,
    R,
    ROOT,
    W,
    actual,
    filehash,
    jsonl,
    now,
    queue,
    read,
    save,
    verify_files,
)


def freeze():
    if (P / "freeze.json").exists():
        verify_files(P / "freeze.json")
        return
    assert not any(
        (W / k).exists() for k in ("episodes", "custodian", "learning", "probes")
    )
    _, s = read(P / "source_selection.json"), read(P / "sample_manifest.json")
    assert (
        read(R / "preflight.json")["won"]
        and len(s["games"]) == 24
        and len(queue()) == 72
    )
    jsonl(R / "planned_slots.jsonl", queue())
    save(
        P / "plan.json",
        dict(
            study="ALF2",
            base=BASE,
            utc=now(),
            source_games=30,
            source_runs=90,
            mixed=8,
            guards=5,
            roles={
                "O": "unchanged original actor",
                "G": "same generic brief, no source observations",
                "L": "ordinary historical mixed and guard trajectories",
            },
            new_split="train only",
            official_seen_or_unseen_access=False,
            primary="L-G",
            necessary_practical="L-O",
            generic_control="G-O",
            n=24,
            arms=3,
            repeats=1,
            kinds=6,
            per_kind=4,
            decision_and_step_budget=50,
            world_seed=1729,
            no_learning_after_freeze=True,
            pre_registered_document="docs/alf2/" + GUIDE,
            source_recollection=False,
            unknown="report technical slots separately; conservative paired bounds over 24",
            sampling="per-game per-decision paired seed; 8 games per arm ordering; separate model + worker per arm",
            bootstrap=dict(
                seed=120602, replicates=10000, unit="paired game stratified by kind"
            ),
            probe="Earliest eligible R3/S3, rescue then loss, first ascending C, distinct floors; three matched single actions only, <=6.",
            candidate="One draw; exact literal excerpt and matching ID for each side; natural action versus consequence and before-visible timing reviewed by auditor. Single plain or fenced JSON object.",
            consolidation="Once per arm, using admitted proposals; at most one structure-only repair. No semantic repair or human rewriting. Empty valid rules allowed.",
            body="same 4 fields; <=6 rules; <=600 tokenizer tokens; empty body keeps shell, no source IDs",
            milestones="sensitivity for initial goal anomalies and same-instance completion; pre-registered guide sections 10-11",
            money=dict(remote_model_requests_allowed=0, remote_api_usd=0, cloud_usd=0),
            trainable_parameters=0,
        ),
    )
    src = [
        *P.rglob("*"),
        ROOT / "docs/alf2" / GUIDE,
        R / "preflight.json",
        R / "planned_slots.jsonl",
        R / "source_inventory.jsonl",
        *ROOT.glob("scripts/alf2_*.py"),
        ROOT / "tests/test_alf2.py",
    ]
    for name in (
        "alf0_actor",
        "alf0_common",
        "alf0_env",
        "alf0_model",
        "alf0_run",
        "alf0_worker",
        "alf1_common",
        "alf1_metrics",
        "alf1_run",
        "alf1_replay",
        "alf1_goal_audit",
        "analyze_alf0",
        "fd9_qwen_model",
        "fd9_qwen_common",
        "experiment_runtime/scheduler",
    ):
        src.append(ROOT / "scripts" / (name + ".py"))
    for name in (
        "plan",
        "freeze",
        "model.lock",
        "environment.lock",
        "data.lock",
        "sample_manifest",
        "exposure_audit",
        "main_seal",
        "diagnostic_seal",
    ):
        src.append(ROOT / "protocol/alf1" / (name + ".json"))
    src.extend(
        [
            ROOT / "protocol/alf1/prompt.txt",
            ROOT / "reports/alf1/manifest.json",
            ROOT / "reports/alf0/manifest.json",
        ]
    )
    save(
        P / "freeze.json",
        dict(
            utc=now(),
            files={
                p.relative_to(ROOT).as_posix(): filehash(p) for p in src if p.is_file()
            },
            selected_sha256=filehash(W / "selected/selected.json"),
            source_packets=read(P / "source_selection.json")["packets"],
            before_learning=True,
            before_holdout_reset=True,
        ),
    )


if __name__ == "__main__":
    freeze()
