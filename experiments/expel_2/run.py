"""Reproducible entry points. 'verify' runs offline using only the standard library."""

import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=["prepare", "blind", "intervene", "analyze", "verify", "run"]
    )
    parser.add_argument(
        "--run-dir", type=Path, help="Isolated working directory for a new repetition"
    )
    args = parser.parse_args()
    import common2

    if args.run_dir:
        common2.WORK = args.run_dir.resolve()
        common2.OUT = common2.WORK / "outputs"
    action = args.action
    if action == "verify":
        from verify2 import verify

        verify()
        return
    from filelock import FileLock

    common2.WORK.mkdir(parents=True, exist_ok=True)
    with FileLock(str(common2.WORK / "run.lock"), timeout=0):
        if action in ("prepare", "run"):
            from prepare_transfer import build

            build()
        if action in ("blind", "run"):
            if (common2.OUT / "blind_complete.json").exists():
                from evaluate_interventions import check_freeze

                check_freeze()
            else:
                from analyze_experiences import run_blind

                run_blind()
        if action in ("intervene", "run"):
            from evaluate_interventions import run_episodes

            run_episodes()
        if action in ("analyze", "run"):
            from analyze_transfer import analyze

            analyze()
        if action == "run":
            from verify2 import verify

            verify()


if __name__ == "__main__":
    main()
