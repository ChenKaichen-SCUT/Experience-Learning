"""One entry point for the original run, checkpoint recovery and fresh reproductions."""

import argparse
from pathlib import Path
import shutil
import subprocess

import expel_paths as paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage",
        nargs="?",
        default="all",
        choices=[
            "all",
            "prepare",
            "learn",
            "retrieve",
            "evaluate",
            "analyze",
            "diagnose",
            "verify",
        ],
    )
    parser.add_argument(
        "--run-dir",
        type=Path,
        help="Independent run directory for new receipts and outputs",
    )
    args = parser.parse_args()
    if args.run_dir:
        new = args.run_dir.resolve()
        new.mkdir(parents=True, exist_ok=True)
        if args.stage != "verify" and not (new / "upstream").exists():
            subprocess.run(
                [
                    "git",
                    "clone",
                    "--local",
                    str(paths.WORK / "upstream"),
                    str(new / "upstream"),
                ],
                check=True,
            )
        if (
            args.stage != "verify"
            and not (new / "tokenizer-cache").exists()
            and (paths.WORK / "tokenizer-cache").exists()
        ):
            shutil.copytree(paths.WORK / "tokenizer-cache", new / "tokenizer-cache")
        paths.WORK, paths.OUT = new, new / "outputs"
    if args.stage == "verify":
        from verify import verify

        verify()
        return
    from filelock import FileLock
    from model import serving
    from environment import freeze_resets
    from data import prepare_manifest, prepare_pool
    from learn import extract
    from retrieval import build
    from capacity import evaluate_all as evaluate
    from checks import preflight
    from analyze_results import analyze
    from diagnostics import diagnose
    from provenance import grammar_smoke, machine_info

    paths.WORK.mkdir(parents=True, exist_ok=True)
    with FileLock(str(paths.WORK / "run.lock"), timeout=0):
        all_stages = args.stage == "all"
        if args.stage == "prepare" or all_stages:
            if not (paths.OUT / "test_manifest.json").exists():
                prepare_manifest()
            if not (paths.OUT / "test_resets.json").exists():
                freeze_resets()
            if not (paths.OUT / "grammar_smoke.json").exists():
                grammar_smoke()
            if not (paths.OUT / "dataset_summary.json").exists():
                with serving():
                    prepare_pool()
        if args.stage == "learn" or (
            all_stages and not (paths.OUT / "final_rules.json").exists()
        ):
            with serving():
                extract()
        if args.stage == "retrieve" or (
            all_stages and not (paths.OUT / "retrieval_trace.jsonl").exists()
        ):
            build()
        if args.stage == "evaluate" or all_stages:
            preflight()
            with serving():
                evaluate()
        if args.stage == "analyze" or all_stages:
            analyze()
        if args.stage == "diagnose" or all_stages:
            with serving():
                diagnose()
            from reports import reports

            machine_info()
            reports()
            from verify import seal, verify

            seal()
            verify()
            return
        machine_info()


if __name__ == "__main__":
    main()
