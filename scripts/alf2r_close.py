"""Read-only engineering checks, direct-memory gate bookkeeping, and stage closure."""

import subprocess
import sys
import unittest
from alf0_model import listeners
from alf2r_common import (
    BASE,
    P,
    R,
    ROOT,
    W,
    W1,
    filehash,
    lines,
    now,
    read,
    save,
    sha,
    verify_files,
)
from alf2r_learn import prompt
from alf2r_material import T_WINDOWS, t_pair
from alf2r_receipts import learning_replay, slate
from alf2r_run import verify_assets
from alf2r_verify import check_privacy
from analyze_alf0 import seconds


def no_probe():
    if read(P / "asset_freeze.json")["route"] != "T":
        return
    assert (R / "qualitative_cases.md").is_file() and (
        R / "replay_verification.json"
    ).is_file()
    dest = P / "diagnostic_gate.json"
    if not dest.exists():
        save(
            dest,
            dict(
                utc=now(),
                selected=[],
                main_sha256=filehash(P / "main_seal.json"),
                n_max=6,
                route="T",
                reason="The protocol permits matched one-step probes only on the abstract L route. Direct historical memory was frozen; no probe was opened.",
            ),
        )


def close():
    verify_assets()
    verify_files(P / "freeze.json")
    asset = read(P / "asset_freeze.json")
    study = read(R / "runtime_metrics.json")
    bill = read(R / "cost_summary.json")
    check = read(R / "replay_verification.json")
    assert (
        not listeners()
        and not subprocess.check_output(
            ["docker", "ps", "-q", "--filter", "name=alf2r-"], text=True
        ).strip()
    )
    assert not subprocess.check_output(
        [
            "git",
            "diff",
            BASE,
            "--name-only",
            "--",
            "reports/alf0",
            "reports/alf1",
            "reports/alf2",
            "protocol/alf2",
            "assets/alf2",
        ],
        text=True,
    ).strip()
    for script in ("alf2_verify.py", "alf1_verify.py", "fd9_qwen_three_report.py"):
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / script), "verify"], check=True
        )
    tf = unittest.defaultTestLoader.discover(
        str(ROOT / "tests"), pattern="test_recovery_alf2r.py"
    )
    result = unittest.TestResult()
    tf.run(result)
    assert result.wasSuccessful() and not result.skipped, (
        result.errors,
        result.failures,
    )
    legacy_tests = {}
    for pattern in ("test_alf1.py", "test_alf2*.py"):
        suite = unittest.defaultTestLoader.discover(
            str(ROOT / "tests"), pattern=pattern
        )
        legacy_result = unittest.TestResult()
        suite.run(legacy_result)
        assert legacy_result.wasSuccessful() and not legacy_result.skipped, (
            legacy_result.errors,
            legacy_result.failures,
        )
        legacy_tests[pattern] = legacy_result.testsRun
    rows = learning_replay()
    slate()
    other = lines(R / "source_check.jsonl")
    assert (
        len(other) == 90 and sum(r["confirmed_cached_responses"] for r in other) == 3701
    )
    if asset["route"] == "T":
        t = asset["assets"]["T"]
        raw = (W / "assets/T.md").read_text(encoding="utf8")
        assert sha(raw.encode()) == t["sha256"]
        if not t["short_first_pair"]:
            selected = [
                t_pair(c, ranges)
                for c, ranges in T_WINDOWS
                if c not in t["omitted_pairs"]
            ]
            assert raw == "\n\n".join([prompt("T-boundary"), *(s for s, _ in selected)])
            assert t["refs"] == [r for _, refs in selected for r in refs]
        for v in t["refs"]:
            assert (
                filehash(W1 / "episodes" / v["run"] / (f"d{v['d']:03}.event.json"))
                == v["file"]
            )
    # Every plan time comparison uses confirmed host UTCs from the same workstation.
    learn = [x["start"] for x in rows]
    sealed = read(P / "freeze.json")["utc"]
    frozen = asset["utc"]
    done = read(P / "main_seal.json")["utc"]
    assert (
        sealed
        <= min(learn)
        <= max(learn)
        < frozen
        < study["formal"]["first_utc"]
        <= study["formal"]["last_utc"]
        <= done
    )
    assert max(x["end"] for x in rows if x["arm"] == "G") < min(
        x["start"] for x in rows if x["arm"] == "L"
    )
    assert all(x["utc"] >= done for x in check["runs"])
    assert not (ROOT / ".local/alf2/custodian").exists()
    n, nobs = check_privacy()
    eng = R / "engineering_checks.json"
    if not eng.exists():
        save(
            eng,
            dict(
                utc=now(),
                old_ALF0_ALF1_ALF2_and_FD9_release_verify=True,
                prospective_tests=result.testsRun,
                legacy_regressions=legacy_tests,
                old_control_steps=55,
                natural_source_runs=90,
                source_confirmed=3701,
                new_non_actor_generations_offline_verified=len(rows),
                independent_actor_replay_count=len(check["runs"]),
                offline_actor_rebuilt=check["decisions"],
                full_ordered_return_and_menu=True,
                at_most_one_dispatch_per_actor_decision=True,
                all_process_configs_match=True,
                new_subjects_after_freeze_only=True,
                G_seal_before_first_L=True,
                balanced_inherited_seeds=True,
                private_game_paths_checked=n,
                distinct_private_observations_checked=nobs,
                preflight_alternative="Standalone ALF0 public verification was executed with the repository environment. Its script requires sibling imports; the ALF1 verifier also invoked it successfully.",
                expected_same_hash="D06 B/C share the entire wire and seed by design, with separate processes, dispatches and confirmed responses. Ledger counts physical calls.",
            ),
        )
    dest = R / "closure.json"
    if not dest.exists():
        utc = now()
        save(
            dest,
            dict(
                utc=utc,
                started_utc=read(W / "system/begin.json")["utc"],
                procedure_wall_through_verification_s=seconds(
                    read(W / "system/begin.json")["utc"], utc
                ),
                base=BASE,
                status="completed",
                route=asset["route"],
                formal_planned=72,
                formal_completed=len(check["runs"]),
                not_started=72 - len(check["runs"]),
                formal_technical_unknown=sum(
                    r["status"] == "technical_unknown"
                    for r in lines(R / "task_results.jsonl")
                ),
                official_engine_only=True,
                independent_replayed_actions=check["steps"],
                local_calls=bill["local_confirmed_calls"],
                remote_model_requests=0,
                remote_api_usd=0,
                prior_release=filehash(ROOT / "reports/alf2/manifest.json"),
                ports_closed=True,
                owned_containers=0,
                ALF3_started=False,
            ),
        )


if __name__ == "__main__":
    close()
