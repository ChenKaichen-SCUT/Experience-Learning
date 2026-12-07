"""Final private attestation before sealing public documents."""

import subprocess
import sys
import unittest
from alf0_model import listeners
from alf3_common import BASE, P, R, ROOT, W, lines, now, read, save
from alf3_fixture import verify_private_fixture
from alf3_run import verify
from alf3_verify import privacy
from analyze_alf0 import seconds


def close():
    if (R / "closure.json").exists():
        return
    verify()
    for s in (
        "summary.md",
        "next_direction.md",
        "qualitative_cases.md",
        "prefix_probes.jsonl",
        "replay_verification.json",
        "cost_summary.json",
    ):
        assert (R / s).is_file()
    testhash = verify_private_fixture()
    flags = {}
    for name in (
        "test_alf3_state.py",
        "test_alf3_public.py",
        "test_alf3_analysis.py",
        "test_alf1.py",
        "test_alf2*.py",
        "test_recovery_alf2r.py",
    ):
        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"), pattern=name)
        result = unittest.TestResult()
        suite.run(result)
        assert result.testsRun and result.wasSuccessful() and not result.skipped, (
            name,
            result.errors,
            result.failures,
        )
        flags[name] = result.testsRun
    for name in ("alf2r_verify", "alf2_verify", "alf1_verify", "verify_alf0_release"):
        args = [] if name == "verify_alf0_release" else ["-I"]
        subprocess.run(
            [sys.executable, *args, str(ROOT / "scripts" / (name + ".py")), "verify"],
            check=True,
        )
    assert (
        not listeners()
        and not subprocess.check_output(
            ["docker", "ps", "-q", "--filter", "name=alf3-"], text=True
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
            "reports/alf2_r",
            "protocol/alf0",
            "protocol/alf1",
            "protocol/alf2",
            "protocol/alf2_r",
            "assets/alf2_r",
        ],
        text=True,
    ).strip()
    private = privacy()
    q = read(P / "freeze.json")
    p = read(P / "probe_seal.json")
    m = read(P / "main_seal.json")
    r = read(R / "replay_verification.json")
    formal = lines(R / "task_results.jsonl")
    bill = read(R / "cost_summary.json")
    checked = read(R / "online_state_validation.json")
    probes = [read(f) for f in (W / "probes").glob("*/result.json")]
    sessions = [
        read(f) for f in (W / "system").glob("*.json") if f.name != "begin.json"
    ]
    sessions.sort(key=lambda s: s["start_utc"])
    expected_processes = {row["run"] for row in [*formal, *probes]} | {
        "state-tokenizer"
    }
    assert (
        len(sessions) == len(expected_processes)
        and {s["label"] for s in sessions} == expected_processes
    )
    assert all(a["end_utc"] <= b["start_utc"] for a, b in zip(sessions, sessions[1:]))
    assert all(
        len({r["reset_sha256"] for r in formal if r["case"] == c}) == 1
        for c in {r["case"] for r in formal}
    )
    assert (
        q["utc"]
        <= min(z["start_utc"] for z in probes)
        <= max(z["end_utc"] for z in probes)
        <= p["utc"]
        <= read(P / "reset_seal.json")["utc"]
        <= min(z["start_utc"] for z in formal)
        <= max(z["end_utc"] for z in formal)
        <= m["utc"]
        <= r["start_utc"]
    )
    assert len(r["runs"]) == 112 and len(formal) == 96 and len(probes) == 16
    assert len(q["files"]) > 0 and bill["unconfirmed_dispatches"] == 0
    utc = now()
    status = dict(
        utc=utc,
        status="completed",
        base=BASE,
        formal_planned=96,
        formal_started=len(formal),
        formal_scored=sum(x["won"] is not None for x in formal),
        technical_unknown=sum(x["won"] is None for x in formal),
        not_started=96 - len(formal),
        prefix_decisions=len(probes),
        new_formal_decisions=bill["formal_calls"],
        new_formal_steps=bill["formal_steps"],
        total_local_generations=bill["local_confirmed_calls"],
        standalone_study_s=seconds(read(W / "system/begin.json")["utc"], utc),
        official_outcomes=True,
        ports_closed=True,
        owned_containers=0,
        remote_model_requests=0,
        remote_api_usd=0,
        purchased_compute_usd=0,
        ALF4_started=False,
    )
    save(
        R / "engineering_checks.json",
        dict(
            utc=utc,
            legacy_verification=True,
            tests=flags,
            private_fixture_roundtrip=testhash,
            preflight_test_amendment=read(R / "preflight_tests.json")[
                "initial_engineering_test"
            ],
            private_scan=private,
            chronological_freeze_probe_reset_holdout_seal_replay=True,
            offline_rebuilt_wires=bill["local_confirmed_calls"],
            asserted_full_official_transitions=r["totals"],
            source_assertions=read(R / "state_audit.json")["field_assertions"],
            online_factual_checks=checked["checked_fields_and_source_bindings"],
            online_flagged_snapshots=len(checked["errors"]),
            no_shared_processes=True,
            individually_attested_processes=len(sessions),
            max_simultaneous_generators=1,
            archived_T_hash_matches=True,
        ),
    )
    save(P / "stage_stop.json", status)
    save(R / "closure.json", status)


if __name__ == "__main__":
    close()
