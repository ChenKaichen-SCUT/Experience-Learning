"""ExpeL-1 reproducible entry point; isolate new work with --run-dir."""

import argparse
import os
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage",
        choices=("all", "replay", "prepare", "learn", "evaluate", "analyze", "verify"),
        nargs="?",
        default="all",
    )
    parser.add_argument("--run-dir", type=Path)
    args = parser.parse_args()
    if args.run_dir:
        os.environ["EXPEL1_RUN_DIR"] = str(args.run_dir.resolve())
    from study import BASE_OUT, OUT, RUN, prepare_transport, read

    if args.stage == "verify":
        from verify1 import verify

        verify()
        return
    from filelock import FileLock
    from learning1 import replay, learn_p1, fixed_prefix_diagnostic
    from games1 import manifest, locked_queries
    from execute1 import evaluate_all

    model = prepare_transport()
    everything = args.stage == "all"
    with FileLock(str(RUN / "run.lock"), timeout=0):
        if everything or args.stage == "replay":
            replay()
        if everything or args.stage == "prepare":
            if not (OUT / "independent_manifest.json").exists():
                manifest()
            if not (OUT / "retrieval_check.json").exists():
                locked_queries()
            from cohort_audit import collect_witnesses, verify_cohort

            if not (OUT / "cohort_audit_inputs.json").exists():
                collect_witnesses()
            verify_cohort()
        if everything or args.stage == "learn":
            if not (OUT / "final_rules_p1.json").exists():
                with model.serving():
                    learn_p1()
        if everything or args.stage == "evaluate":
            with model.serving():
                assert read(OUT / "model_runtime.json") == read(
                    BASE_OUT / "model_runtime.json"
                )
                evaluate_all()
                fixed_prefix_diagnostic()
        if everything or args.stage == "analyze":
            from analysis1 import analyze
            from reporting1 import reports
            from verify1 import seal, verify

            analyze()
            reports()
            seal()
            verify()


if __name__ == "__main__":
    main()
