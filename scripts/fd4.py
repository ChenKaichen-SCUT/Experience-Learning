"""Command line for this frozen FD4 diagnostic experiment."""

import argparse
import asyncio

from common import ROOT, read, sha
from fd4_paths import FD, P


def public_verify():
    """Read-only public artifact check. No environment, credentials or local data needed."""
    import json
    from decimal import Decimal

    report = ROOT / "reports/fd4"
    release = read(report / "manifest.json")
    for name, entry in release["files"].items():
        path = (ROOT / name).resolve()
        if (
            not path.is_relative_to(ROOT)
            or path.stat().st_size != entry["bytes"]
            or sha(path.read_bytes()) != entry["sha256"]
        ):
            raise ValueError("Manifest mismatch: " + name)

    def lines(name):
        return [
            json.loads(s)
            for s in (report / name).read_text(encoding="utf8").splitlines()
        ]

    costs = read(report / "cost_summary.json")
    calls = lines("calls.redacted.jsonl")
    if sum((Decimal(str(r["known_cost_usd"])) for r in calls), Decimal(0)) != Decimal(
        str(costs["known_usd"])
    ):
        raise ValueError("Public costs do not reconcile")
    for filename in ("visibility_pairs.jsonl", "relation_repair_pairs.jsonl"):
        for pair in lines(filename):
            base, modified = ("S", "R") if pair["diagnostic"] == "D1" else ("Q0", "Q1")
            correct = (pair["arms"][base]["correct"], pair["arms"][modified]["correct"])
            expected = {
                (False, True): "improved",
                (True, False): "harmed",
                (True, True): "both_correct",
                (False, False): "both_wrong",
            }.get(correct, "unknown")
            if pair["transition"] != expected:
                raise ValueError("Public paired score mismatch")
    print(
        "Verified", len(release["files"]) + 1, "public FD4 files and the paired results"
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "command",
        choices=(
            "serve",
            "preflight",
            "diagnose-visibility",
            "audit-relations",
            "diagnose-relations",
            "score",
            "report",
            "verify",
            "seal",
        ),
    )
    p.add_argument("--control", action="store_true")
    p.add_argument("--positive", action="store_true")
    p.add_argument("--staged", action="store_true")
    p.add_argument("--manifest", action="store_true")
    p.add_argument("--public-only", action="store_true")
    args = p.parse_args()
    if args.command == "serve":
        from fd4_service import serve

        serve()
    elif args.command == "preflight":
        if (FD / "system/closed.json").exists():
            raise SystemExit("FD4 is sealed; use verify")
        from fd4_preflight import preflight
        from fd4_setup import check

        if not (P / "api_schema.json").exists():
            check()
        preflight()
    elif args.command in ("diagnose-visibility", "diagnose-relations"):
        from fd4_run import run_order

        if args.command == "diagnose-visibility":
            order = (
                ["T07-P"]
                if args.positive
                else read(P / "visibility_plan.json")["order"]
            )
        elif args.control:
            control = read(P / "relation_control.json")
            order = [control["state"]["case"] + "-" + k for k in control["order"]]
        else:
            order = ["T03-Q0", "T03-Q1"]
        asyncio.run(run_order(order))
    elif args.command == "audit-relations":
        from fd4_audit import scan
        from fd4_review import analyze

        scan()
        analyze()
    elif args.command == "score":
        from fd4_score import score

        for f in sorted((FD / "review").glob("*.blind.json")):
            case, arm = f.name.split(".")[0].split("-")
            score(case, arm)
    elif args.command == "report":
        from fd4_report import build

        pairs, cost = build()
        print([(p["case"], p["transition"]) for p in pairs], cost["known_usd"])
    elif args.command == "verify":
        if args.public_only:
            public_verify()
            return
        from fd4_verify import verify

        verify(args.manifest, args.staged)
    else:
        from common import dump
        from fd4_control import rows
        from fd4_paths import iso

        if not (FD / "system/closed.json").exists():
            if any(r["status"] == "pending" for r in rows()):
                raise RuntimeError("An attempt is still pending")
            dump(
                FD / "system/closed.json",
                {"sealed_utc": iso(), "reason": "diagnostic collection finished"},
            )
        (FD / "system/stop").touch()


if __name__ == "__main__":
    main()
