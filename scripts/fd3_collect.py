"""Run the frozen original queue, preserving every first attempt and both stage limits."""

import asyncio
from decimal import Decimal as D
from statistics import median

from common import dump, read
from fd3_control import rows
from fd3_paths import FD, P, epoch, iso, left, now, phase
from fd3_retrieve import client
from fd3_run import ArmRun
from fd3_score import score


def exposure():
    return sum(
        (
            D(
                str(
                    r["known_cost_usd"]
                    if r.get("known_cost_usd") is not None
                    else r["reserved_usd"]
                )
            )
            for r in rows("http")
            if r["account"] == "A"
        ),
        D(0),
    )


async def collect():
    plan = read(P / "plan.json")
    if phase()["phase"] == "0":
        if now() >= epoch(plan["setup_deadline_utc"]):
            raise TimeoutError("Preflight deadline")
        for f in (
            "format_ok.json",
            "model_list.json",
            "ready.json",
            "preflight_tests.json",
        ):
            if not (FD / "system" / f).is_file():
                raise RuntimeError("Preflight incomplete " + f)
        for f in (
            "price_snapshot.json",
            "sources.lock.json",
            "config.redacted.json",
            "sample_manifest.redacted.json",
        ):
            read(P / f)
        dump(
            FD / "system/phase.json",
            {
                "phase": "A",
                "start_utc": iso(),
                "end_utc": iso(min(now() + 3300, epoch(plan["experiment_cutoff_utc"]))),
            },
        )
        dump(FD / "system/A_started.json", phase())
    if phase()["phase"] != "A" or (FD / "system/A_end.json").exists():
        return
    results = []
    admission_file = FD / "system/admissions.json"
    estimates = read(admission_file) if admission_file.is_file() else []
    reason = "queue_end"
    costs = []
    async with client() as conn:
        for i, s in enumerate(read(P / "sample_manifest.redacted.json")["cases"]):
            case = s["case"]
            rid = case + "-O"
            path = FD / "runs" / (rid + ".trajectory.json")
            if i >= 6 and min(results.count(True), results.count(False)) >= 2:
                reason = "reserve_success_and_failure_targets_met"
                break
            # FD2 observed 7-8 s/search and 12-search cost; allow context growth as well as a final and grading.
            times = [v["elapsed"] for v in costs]
            sec = max(400, 1.15 * median(times)) if times else 475
            dollars = (
                max(0.085, 1.25 * median([v["usd"] for v in costs])) if costs else 0.105
            )
            if not any(record["case"] == case for record in estimates):
                estimates.append(
                    {
                        "case": case,
                        "timestamp": iso(),
                        "expected_seconds": round(sec, 1),
                        "expected_usd": round(dollars, 6),
                        "available_seconds": round(left(), 1),
                        "available_usd": float(D(".70") - exposure()),
                    }
                )
            dump(FD / "system/admissions.json", estimates)
            if not path.exists() and (
                left() < sec or D(".70") - exposure() < D(str(dollars))
            ):
                reason = "forecast_exceeds_remaining_A_time_or_funds"
                break
            run = await ArmRun(case, "O", conn, "").go()
            try:
                grade = score(case, "O")
            except Exception as err:
                grade = {"correct": None}
                reason = "grading_" + type(err).__name__
            results.append(grade["correct"])
            receipts = [
                r for r in rows("http") if r.get("case") == case and r["account"] == "A"
            ]
            costs.append(
                {
                    "elapsed": run["seconds"],
                    "usd": sum(
                        r.get("known_cost_usd") or r["reserved_usd"] for r in receipts
                    ),
                }
            )
            print(
                case,
                run["status"],
                grade["correct"],
                "stage exposure",
                exposure(),
                flush=True,
            )
            if run["status"] == "truncated":
                continue
            if run.get("fault") or any(
                r["status"] == "identity_changed" for r in receipts
            ):
                reason = (
                    run["fault"] or reason
                    if reason != "queue_end"
                    else run.get("fault") or "unscored"
                )
                break
    dump(
        FD / "system/A_end.json",
        {"utc": iso(), "reason": reason, "started": len(results)},
    )


if __name__ == "__main__":
    asyncio.run(collect())
