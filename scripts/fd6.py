"""FD6 stage entry points. A sealed study can only be inspected or verified."""

import argparse
import asyncio
import time
from datetime import datetime

from common import dump, read, write
from fd6_paths import FD, LEARN, P, R, initialize, live, utc


def main():
    pa = argparse.ArgumentParser()
    pa.add_argument(
        "stage",
        choices=(
            "freeze",
            "service",
            "preflight",
            "baseline",
            "diagnose",
            "validate",
            "transfer",
            "evaluate",
            "report",
            "verify",
            "seal",
            "public-verify",
        ),
    )
    stage = pa.parse_args().stage
    if stage == "public-verify":
        from fd6_release import verify

        print(verify())
        return
    initialize()
    if stage not in ("report", "verify", "seal"):
        live()
    if stage == "freeze":
        from fd6_setup import setup

        setup()
    elif stage == "service":
        from fd6_service import serve

        serve()
    elif stage == "preflight":
        from fd6_baseline import provider
        from fd6_sandbox import self_test
        from fd6_search import calibrate
        from fd6_setup import setup
        from fd6_verify import old_anchor

        setup()
        self_test()
        asyncio.run(calibrate())
        old_anchor()
        provider()
    elif stage == "baseline":
        from fd6_baseline import original, provider
        from fd6_runner import run
        from fd6_score import scored

        provider()

        async def all_sources():
            await original()
            for c in LEARN:
                await scored(read(FD / "runs" / ("learn-" + c + "-O.json")))
            for a in "PH":
                await scored(
                    await run("reference-T07-" + a, "T07", a, "source_reference")
                )

        asyncio.run(all_sources())
    elif stage == "diagnose":
        from fd6_resume_learning import resolved_learning as learn

        asyncio.run(learn())
    elif stage == "validate":
        from fd6_evaluate import frozen
        from fd6_freeze import final_audit

        final_audit()
        frozen()
        for c in LEARN:
            for a in "ABC":
                assert (FD / "final_assets" / (a + "-" + c + ".json")).exists()
        for p in (FD / "resolved").glob("*.json"):
            if "." not in p.stem:
                d = read(p)
                assert not d["accepted"] or (
                    d["trial"]
                    and d["benefit"]
                    and d["guard_ok"]
                    and d["review"]["decision"] == "retain"
                )
        print("Source checks and arm assets verified")
    elif stage in ("transfer", "evaluate"):
        from fd6_evaluate import evaluate, transfer

        asyncio.run(transfer() if stage == "transfer" else evaluate())
    elif stage == "report":
        from fd6_report import generate

        generate()
    elif stage == "verify":
        from fd6_design import audit as design_checks
        from fd6_privacy import audit as private_data_check
        from fd6_verify import authenticated

        counts = authenticated()
        checks = {
            "receipts": counts,
            "design": design_checks(),
            "public_data_checks": private_data_check(),
            "prior_files": read(P / "prior_files.lock.json"),
            "retriever": read(FD / "system/ready.json"),
            "provider": read(FD / "system/format.json"),
            "sandbox": read(FD / "system/sandbox.json"),
            "source_hashes_rechecked": True,
            "held_answers_sealed": read(FD / "system/new_first_answers.json"),
        }
        path = R / "engineering_checks.json"
        if (FD / "system/closed.json").exists():
            original = read(path)
            assert {k: v for k, v in original.items() if k != "verified_utc"} == checks
        else:
            dump(path, {**checks, "verified_utc": utc()})
    else:
        # Descriptive report and release must already exist before closing the paid service.
        for name in (
            "engineering_checks.json",
            "summary.md",
            "qualitative_cases.md",
            "next_direction.md",
            "comparison_summary.json",
            "cost_summary.json",
        ):
            if not (R / name).is_file():
                raise RuntimeError("Incomplete release: " + name)
        if not (FD / "system/closed.json").exists():
            from fd6_paths import immutable

            immutable(
                FD / "system/closed.json",
                {"utc": utc(), "study": "FD6", "reason": "fixed schedule completed"},
            )
        write(FD / "system/stop", "FD6 sealed\n")
        while not (FD / "system/service_end.json").exists():
            time.sleep(0.5)
        end = read(FD / "system/service_end.json")
        start = read(FD / "system/server.json")["start_utc"]
        elapsed = datetime.fromisoformat(end["end_utc"]) - datetime.fromisoformat(start)
        dump(
            R / "closure.json",
            {
                "close": read(FD / "system/closed.json"),
                "service": end,
                "service_start_utc": start,
                "service_wall_seconds": round(elapsed.total_seconds(), 3),
                "last_generation_settlement_utc": read(R / "cost_summary.json")[
                    "last_http"
                ],
            },
        )


if __name__ == "__main__":
    main()
