"""Seal a failed learning admission without creating treatments or scored actor slots."""

import subprocess
import sys
from alf0_model import listeners
from alf2_common import (
    A,
    ARMS,
    BASE,
    CASES,
    GUARDS,
    P,
    R,
    ROOT,
    W,
    filehash,
    jsonl,
    lines,
    now,
    queue,
    read,
    save,
    verify_files,
)
from alf2_learn import learning
from analyze_alf0 import seconds


def runtime():
    costs = lines(R / "learning_receipts.redacted.jsonl")
    model = read(P / "model.lock.json")
    sessions = [
        read(p) for p in sorted((W / "system").glob("*.json")) if "label" in read(p)
    ]
    assert all(
        s["args"][3:] == model["argv"]
        and s["defaults"] == model["defaults"]
        and s["offloaded"] == s["total_layers"] == 37
        and s["context"] == 16384
        for s in sessions
    )
    assert len(sessions) == 18 and all(not x["remote_model_requests"] for x in costs)

    def group(arm, part):
        calls = [
            m
            for m in costs
            if (not arm or m["arm"] == arm)
            and (part == "all" or (m["stage"] == "candidate") == (part == "candidates"))
        ]
        serving = [
            s
            for s in sessions
            if (
                not arm
                or (
                    s["label"].startswith("learn-" + ("G" if arm == "G" else "B"))
                    or s["label"] == "merge-" + arm
                )
            )
            and (
                part == "all"
                or s["label"].startswith("learn-") == (part == "candidates")
            )
        ]
        samples = [v for s in serving for v in s["samples"]]
        first = min(s["start_utc"] for s in serving)
        last = max(s["end_utc"] for s in serving)
        return dict(
            generations=len(calls),
            processes=len(serving),
            start_utc=first,
            end_utc=last,
            span_s=seconds(first, last),
            active_process_wall_sum_s=sum(
                seconds(s["start_utc"], s["end_utc"]) for s in serving
            ),
            model_startup_sum_s=sum(s["load_s"] for s in serving),
            input_tokens=sum(x["usage"]["prompt_tokens"] for x in calls),
            generated_tokens=sum(x["usage"]["completion_tokens"] for x in calls),
            uncached_input_tokens=sum(x["timings"]["prompt_n"] for x in calls),
            cached_input_tokens=sum(x["timings"]["cache_n"] for x in calls),
            prefill_s=sum(x["timings"]["prompt_ms"] for x in calls) / 1000,
            decode_s=sum(x["timings"]["predicted_ms"] for x in calls) / 1000,
            model_http_s=sum(x["http_s"] for x in calls),
            measured_write_s=sum(
                x["request_and_dispatch_write_s"] + x["response_write_s"] for x in calls
            ),
            max_input=max(x["counted"] for x in calls),
            peak_gpu_mib=max(x["vram_mib"] for x in samples),
            peak_gpu_c=max(x["gpu_temperature_c"] for x in samples),
            peak_rss_bytes=max(x.get("generator_rss_bytes", 0) for x in samples),
            peak_host_ram_used_bytes=max(x["ram_used"] for x in samples),
            min_available_ram_bytes=min(x["ram_available"] for x in samples),
            all_processes_full_gpu=True,
            samples=len(samples),
        )

    allg = group(None, "all")
    groups = {
        arm: {s: group(arm, s) for s in ("candidates", "consolidation")}
        for arm in ("G", "L")
    }
    save(
        R / "runtime_metrics.json",
        dict(
            model=allg,
            stage=groups,
            source_verification_s=read(P / "source_import.lock.json")["wall_s"],
            sample_selection_s=read(P / "exposure_audit.json")["wall_s"],
            preflight_s=read(R / "preflight.json")["wall_s"],
            learning_receipt_replay_s=read(R / "learning_replay.json")["wall_s"],
            formal_wall_s=0,
            formal_replay_s=0,
            diagnostic_s=0,
            formal_score_s=0,
            model_accounting="process spans include startup, inference and local writes. HTTP includes prefill/decode. Inter-stage gaps include setup, review and other work.",
            processes=[
                dict(
                    label=s["label"],
                    start_utc=s["start_utc"],
                    end_utc=s["end_utc"],
                    load_s=s["load_s"],
                    offloaded=s["offloaded"],
                    log_sha256=s["log_sha256"],
                )
                for s in sessions
            ],
        ),
    )
    save(
        R / "cost_summary.json",
        dict(
            study="ALF2",
            local_generations=len(costs),
            candidate_requests=sum(x["stage"] == "candidate" for x in costs),
            consolidation_requests=sum(x["stage"] == "merge" for x in costs),
            structure_repair_requests=sum(x["stage"] == "repair" for x in costs),
            input_tokens=allg["input_tokens"],
            generated_tokens=allg["generated_tokens"],
            cached_input_tokens=allg["cached_input_tokens"],
            uncached_input_tokens=allg["uncached_input_tokens"],
            smoke_env_steps=55,
            source_new_generations=0,
            source_new_env_steps=0,
            formal_generations=0,
            formal_env_steps=0,
            probe_generations=0,
            model_judge_requests=0,
            remote_model_requests=0,
            api_usd=0,
            purchased_compute_usd=0,
            electricity_kwh=None,
            electricity_usd=None,
        ),
    )


def close():
    verify_files(P / "freeze.json")
    assert not listeners()
    assert not any((W / k).exists() for k in ("custodian", "episodes", "probes"))
    assert not any(
        (P / k).exists()
        for k in ("asset_freeze.json", "reset_seal.json", "main_seal.json")
    )
    asserts = read(R / "asset_comparison.json")
    sample = read(P / "sample_manifest.json")
    for arm in ("G", "L"):
        assert (
            not asserts[arm]["consolidated"]
            and not asserts[arm]["calls"][-1]["valid_fields_and_lineage"]
        )
        assert not (A / (arm + ".md")).exists()
        source = read(R / ("admission_" + arm + ".json"))
        assert not any(x["admit"] for x in source.values())
        save(
            A / (arm + ".provenance.json"),
            dict(
                arm=arm,
                status="no_eligible_asset",
                admitted_candidates=[],
                emitted_actor_body=False,
                candidate_audit_sha256=filehash(R / ("admission_" + arm + ".json")),
                consolidation=asserts[arm]["calls"],
                final_response_sha256=filehash(
                    learning(arm) / "http/repair.response.json"
                ),
                source_guard_games=list(GUARDS) if arm == "L" else [],
            ),
        )
    dest = P / "stage_stop.json"
    if not dest.exists():
        save(
            dest,
            dict(
                utc=now(),
                stage="asset_admission",
                status="blocked",
                guide_sections=["7.2", "7.3", "8", "9", "10.5"],
                cause="No approved proposals; neither completed consolidation produced a valid manual or a valid empty rules result.",
                admissible_arms={"O": True, "G": False, "L": False},
                valid_empty_manual={"G": False, "L": False},
                freeze_sha256=filehash(P / "freeze.json"),
                learning_receipts_sha256=filehash(
                    R / "learning_receipts.redacted.jsonl"
                ),
                asset_audit_sha256=filehash(R / "asset_comparison.json"),
                new_game_resets=0,
                formal_planned=72,
                formal_started=0,
                formal_scored=0,
            ),
        )
    jsonl(
        R / "slot_disposition.jsonl",
        [
            dict(
                s,
                status="not_started",
                official_won=None,
                decisions=None,
                steps=None,
                reason="asset_admission_blocked",
            )
            for s in queue()
        ],
    )
    for n in (
        "task_results.jsonl",
        "prefix_probes.jsonl",
        "behavior_events.redacted.jsonl",
        "recovery_events.jsonl",
        "paired_cases.jsonl",
    ):
        jsonl(R / n, [])
    jsonl(
        R / "per_game.jsonl",
        [
            dict(
                case=c,
                kind=sample["games"][c]["kind"],
                floor=sample["games"][c]["floor_cluster"],
                status={a: "not_started" for a in ARMS},
                official_won={a: None for a in ARMS},
            )
            for c in CASES
        ],
    )

    def arms(n):
        return {
            a: dict(
                planned=n,
                not_started=n,
                completed=0,
                official_wins=0,
                official_losses=0,
                technical_unknown=0,
                rate=None,
            )
            for a in ARMS
        }

    jsonl(R / "per_family.jsonl", [dict(kind=k, arms=arms(4)) for k in range(1, 7)])
    save(
        R / "comparison_summary.json",
        dict(
            arms=arms(24),
            pairs={
                k: dict(
                    both_scored=0,
                    rescues=None,
                    regressions=None,
                    rate_difference=None,
                    interval=None,
                )
                for k in ("L-G", "L-O", "G-O")
            },
            reason="No actor saw a holdout game; the independent effects and protection denominators are unobserved.",
        ),
    )
    save(
        R / "behavior_summary.json",
        dict(
            trajectories=0,
            R1=None,
            R3=None,
            S3=None,
            goal_progress=None,
            scope="no formal actions",
        ),
    )
    save(
        R / "goal_audit.json",
        dict(
            scope="holdout initial-state anomaly audit requires a sealed main evaluation",
            cases_inspected_after_evaluation=0,
            initial_state_selection_fingerprints=24,
            observed_goal_completions=None,
        ),
    )
    save(
        P / "diagnostic_gate.json",
        dict(
            open=False,
            reason="No frozen manual, scored primary trajectories or matched discordances",
            planned_probe_slots=0,
            executed=0,
        ),
    )
    save(
        R / "replay_verification.json",
        dict(
            source_cached_decisions=read(P / "source_import.lock.json")[
                "model_receipts"
            ],
            source_runs=90,
            new_learning_responses=read(R / "learning_replay.json")["requests"],
            source_recollection=False,
            new_formal_runs_available=0,
            new_formal_runs_replayed=0,
            old_smoke_real_worker_steps=55,
            formal_environment_replay="not applicable, no formal dispatch",
            replay_generation_requests=0,
        ),
    )
    runtime()
    legacy = read(ROOT / "reports/alf1/closure.json")["byte_checked_legacy_manifests"]
    assert all(filehash(ROOT / n) == h for n, h in legacy.items())
    subprocess.run(
        [sys.executable, str(ROOT / "scripts/alf1_verify.py"), "verify"], check=True
    )
    assert not subprocess.check_output(
        ["docker", "ps", "-q", "--filter", "name=alf2-"], text=True
    ).strip()
    assert not subprocess.check_output(
        [
            "git",
            "diff",
            BASE,
            "--name-only",
            "--",
            "protocol/alf0",
            "protocol/alf1",
            "reports/alf0",
            "reports/alf1",
            "reports/fd9",
            "reports/fd9_qwen",
        ],
        text=True,
    ).strip()
    dest = R / "closure.json"
    if not dest.exists():
        utc = now()
        start = read(W / "system/begin.json")["utc"]
        save(
            dest,
            dict(
                utc=utc,
                started_utc=start,
                study_wall_through_receipt_audit_s=seconds(start, utc),
                report_assembly_until_closure_s=seconds(
                    read(W / "audit/report_started.json")["utc"], utc
                ),
                status="stopped_at_asset_admission",
                completed_main_evaluation=False,
                remaining_holdout_unexposed=True,
                source_trajectory_count=90,
                source_generations=0,
                local_learning_requests=20,
                formal_not_started=72,
                probes=0,
                legacy_manifests=legacy,
                alf1_release_sha256=filehash(ROOT / "reports/alf1/manifest.json"),
                base=BASE,
                local_generator_and_retriever_ports_closed=True,
                owned_docker_workers=0,
                ALF3_started=False,
                engineering_deviation="The validator stopped at the first structural error. An existing provenance error in L was recognized in the later full audit; L received one structure-only repair despite a substantive defect. Neither original nor repaired output qualifies.",
            ),
        )


if __name__ == "__main__":
    close()
