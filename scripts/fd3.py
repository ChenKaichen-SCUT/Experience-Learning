"""FD3 stage entry points. A sealed run supports offline inspection and verification."""

import argparse
import asyncio

from common import read
from fd3_paths import FD, REPORT, P, phase


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "command",
        choices=["preflight", "collect", "inspect", "repair", "report", "verify"],
    )
    args, rest = cli.parse_known_args()
    if args.command == "verify":
        import sys

        from fd3_verify import main as verify

        sys.argv = [sys.argv[0], *rest]
        verify()
        return
    if rest:
        cli.error("Unexpected arguments: " + " ".join(rest))
    if args.command == "preflight":
        if (REPORT / "retriever_preflight.json").exists() and (
            FD / "system/preflight_tests.json"
        ).is_file():
            print(
                "Recorded preflight",
                read(REPORT / "retriever_preflight.json")["ready_utc"],
            )
            return
        from fd3_paths import epoch, now

        if phase()["phase"] != "0" or now() >= epoch(
            read(P / "plan.json")["setup_deadline_utc"]
        ):
            raise RuntimeError("FD3-0 closed")
        from fd3_http import format_probe
        from fd3_retrieve import calibrate
        from fd3_sample import select
        from fd3_setup import models, prices, resources

        resources()
        prices()
        select()
        models()
        asyncio.run(calibrate())
        format_probe()
    elif args.command == "collect":
        from fd3_collect import collect

        asyncio.run(collect())
    elif args.command == "inspect":
        from fd3_inspect import inspect

        inspect()
    elif args.command == "repair":
        from fd3_repair import repair

        asyncio.run(repair())
    elif args.command == "report":
        from fd3_report import export

        export()


if __name__ == "__main__":
    main()
