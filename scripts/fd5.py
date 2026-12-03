"""FD5 stage-local entry points. The published FD5 evaluation is closed."""

import argparse
import asyncio
import socket
import subprocess
import time

from common import dump, read, write
from fd5_paths import FD, ROOT, P, epoch, iso, now


def seal():
    for name in ("main_end", "diagnostic_end"):
        read(FD / "system" / (name + ".json"))
    if (P / "diagnostic_amendment.json").exists():
        read(FD / "system/diagnostic_second_end.json")
    if (P / "financial_authorization.json").exists():
        read(FD / "system/diagnostic_authorized_end.json")
    path = FD / "system/closed.json"
    if not path.exists():
        dump(
            path,
            {
                "utc": iso(),
                "paid_scheduling_closed": True,
                "reason": "Frozen main queue and conditional local stage ended",
            },
        )
    write(FD / "system/stop", "FD5 closed\n")
    for _ in range(70):
        if (FD / "system/service_end.json").exists():
            break
        time.sleep(0.25)
    if not (FD / "system/service_end.json").exists():
        raise RuntimeError("Own retrieval service has not stopped")
    with socket.socket() as sock:
        sock.settimeout(0.3)
        if sock.connect_ex(("127.0.0.1", 18081)) == 0:
            raise RuntimeError("Retrieval port still open")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=(
            "preflight",
            "serve",
            "calibrate",
            "freeze",
            "run",
            "audit",
            "review",
            "diagnose",
            "report",
            "seal",
            "manifest",
            "verify",
            "remote",
        ),
    )
    parser.add_argument("--staged", action="store_true")
    parser.add_argument("--commit")
    args = parser.parse_args()
    if args.command in (
        "preflight",
        "serve",
        "calibrate",
        "freeze",
        "run",
        "diagnose",
    ) and (
        (FD / "system/closed.json").exists()
        or now() >= epoch(read(P / "plan.json")["experiment_cutoff_utc"])
    ):
        parser.error("The frozen FD5 scheduling period has ended.")
    if args.command == "preflight":
        from fd5_setup import check

        if not (P / "sources.lock.json").exists():
            check()
        from fd5_preflight import preflight

        if not (FD / "system/format_ok.json").exists():
            preflight()
    elif args.command == "serve":
        from fd5_service import serve

        serve()
    elif args.command == "calibrate":
        from fd5_retrieve import calibrate

        asyncio.run(calibrate())
    elif args.command == "freeze":
        from fd5_sample import freeze

        freeze()
    elif args.command == "run":
        from fd5_schedule import run

        asyncio.run(run())
    elif args.command == "audit":
        from fd5_audit import freeze_results

        print(freeze_results()["review"])
    elif args.command == "review":
        from fd5_review import freeze_review

        print(freeze_review()["decision_states"])
    elif args.command == "diagnose":
        from fd5_diagnose import run

        asyncio.run(run())
    elif args.command == "report":
        from fd5_report import generate, render_cases, render_summary

        generate()
        from fd5_diagnose import publish

        publish()
        narrative = FD / "analysis/narrative.json"
        if narrative.is_file():
            render_summary(read(narrative))
            render_cases(read(narrative))
    elif args.command == "seal":
        seal()
    else:
        from fd5_verify import build_manifest, remote, verify

        if args.command == "manifest":
            build_manifest()
        elif args.command == "verify":
            print("Verified files:", verify(args.staged))
        elif args.command == "remote":
            print(
                remote(
                    args.commit
                    or subprocess.check_output(
                        ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
                    ).strip()
                )
            )


if __name__ == "__main__":
    main()
