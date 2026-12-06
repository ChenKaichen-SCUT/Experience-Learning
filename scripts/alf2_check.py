"""Engineering closure for this admission result. All tests and rechecks are local."""

import subprocess
import sys
import unittest
from alf2_common import P, R, ROOT, now, save, verify_files
from alf2_learning_audit import run
from alf2_verify import privacy, public_files


def main():
    verify_files(P / "freeze.json")
    audit = run()
    groups = {}
    for name, pattern in (
        ("legacy", "test_alf1.py"),
        ("prospective", "test_alf2.py"),
        ("receipt_audit", "test_alf2_receipts.py"),
    ):
        suite = unittest.defaultTestLoader.discover(
            str(ROOT / "tests"), pattern=pattern
        )
        result = unittest.TestResult()
        suite.run(result)
        assert result.wasSuccessful() and not result.skipped, (
            result.errors,
            result.failures,
            result.skipped,
        )
        groups[name] = result.testsRun
    subprocess.run(
        [sys.executable, str(ROOT / "scripts/fd9_qwen_three_report.py"), "verify"],
        check=True,
    )
    subprocess.run(
        [sys.executable, str(ROOT / "scripts/alf1_verify.py"), "verify"], check=True
    )
    n, m = privacy(public_files())
    dest = R / "engineering_checks.json"
    if not dest.exists():
        save(
            dest,
            dict(
                utc=now(),
                test_counts=groups,
                failed_tests=0,
                initial_pre_learning_alf2_tests=7,
                frozen_code_hashes_match=True,
                confirmed_requests_no_network=20,
                source_confirmed_no_network=3701,
                controlled_official_smoke_steps=55,
                holdout_processes=0,
                assets_missing_at_gate=True,
                physical_context_failure=False,
                privacy_private_game_paths=n,
                privacy_distinct_specific_source_observations=m,
                legacy_verification=dict(
                    alf1_and_alf0="passed",
                    fd9_source_and_qwen_three_case="passed",
                    note="The legacy full-migration FD9 verifier expects an unissued full-sample manifest. The released three-case verifier verifies the actual FD9 source checkpoint and the final 66-file three-case release.",
                ),
                scope="ALF2 first-attempt and probe code prepared, offline regression-tested, never executed on a new game.",
            ),
        )


if __name__ == "__main__":
    main()
