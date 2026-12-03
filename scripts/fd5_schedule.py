"""Spend-limited serial triplets. Admission reads resource usage and technical status only."""

import asyncio
import statistics

from common import read, sha
from fd5_control import rows
from fd5_http import save
from fd5_paths import FD, P, iso, left
from fd5_retrieve import client
from fd5_run import FirstRun
from fd5_score import score


def usage(records):
    h = [r for r in records if r["kind"] == "http"]
    return {
        "usd": sum(
            r["known_cost_usd"]
            if r["known_cost_usd"] is not None
            else r["reserved_usd"]
            for r in h
        ),
        "http": len(h),
        "tools": len(records) - len(h),
    }


def admit(previous):
    p = read(P / "plan.json")
    rule = p["triplet_admission"]
    u = usage([r for r in rows() if r["account"] == "main"])
    remain = {
        "seconds": left(),
        "usd": p["phase_caps"]["main"] - u["usd"] - rule["reserve_close_main_usd"],
        "tools": p["tool_caps"]["main"] - u["tools"],
        "http": p["http_caps"]["main"] - u["http"],
    }
    forecast = {
        k: max(
            rule["min_" + k],
            rule["scale_observed_median_triplet"]
            * statistics.median(r[k] for r in previous)
            if previous
            else 0,
        )
        for k in ("seconds", "usd", "tools", "http")
    }
    insufficient = [k for k in remain if remain[k] < forecast[k]]
    if (FD / "system/identity_stop.json").exists():
        insufficient.append("provider_identity")
    return {
        "utc": iso(),
        "remaining": remain,
        "forecast": forecast,
        "stop": insufficient,
    }


def isolated_grade(case, arm):
    try:
        return score(case, arm)
    except Exception as exc:  # noqa: BLE001 - persist third-party failures as technical unknowns
        path = FD / "runs" / (case + "-" + arm + ".trajectory.json")
        record = {
            "correct": None,
            "method": "unknown_grader_failure",
            "error_type": type(exc).__name__,
            "trajectory_sha256": sha(path.read_bytes()),
        }
        save(FD / "scoring" / (case + "-" + arm + ".judgment.json"), record)
        return record


async def run():
    if (FD / "system/main_end.json").exists():
        return
    required = [
        P / "config.redacted.json",
        P / "required_fields.json",
        P / "review_rules.md",
        P / "sample_manifest.redacted.json",
        FD / "system/format_ok.json",
    ]
    if not all(p.exists() for p in required):
        raise RuntimeError("Missing frozen preflight inputs")
    prev = []
    stops = []
    async with client() as c:
        for item in read(P / "sample_manifest.redacted.json")["cases"]:
            case = item["case"]
            group = FD / "system" / (case + ".group.json")
            admission = FD / "system" / (case + ".admission.json")
            if group.exists():
                prev.append(read(group))
                continue
            gate = read(admission) if admission.exists() else admit(prev)
            if not admission.exists():
                save(admission, gate)
            if gate["stop"]:
                stops = gate["stop"]
                break
            for arm in item["order"]:
                if left() <= 0 or (FD / "system/identity_stop.json").exists():
                    stops = ["clock_or_identity"]
                    break
                await FirstRun(case, arm, c).go()
                await asyncio.to_thread(isolated_grade, case, arm)
            if stops:
                break
            selected = [
                r for r in rows() if r.get("case") == case and r["account"] == "main"
            ]
            from fd5_paths import epoch

            metric = usage(selected) | {"seconds": epoch(iso()) - epoch(gate["utc"])}
            save(group, metric)
            prev.append(metric)
    save(
        FD / "system/main_end.json",
        {"utc": iso(), "stop": stops or ["fixed_queue_exhausted"]},
    )
    print("Main queue sealed", stops or ["fixed_queue_exhausted"], flush=True)


if __name__ == "__main__":
    asyncio.run(run())
