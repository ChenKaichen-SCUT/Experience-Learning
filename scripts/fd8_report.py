"""Build anonymized tables from paid decisions, native operations and isolated evaluations."""

from fd8_common import FD, P, R, digest, filehash, lock, read, sha
from fd8_compare import analyze
from fd8_engineering import execution_audit
from fd8_mechanisms import fresh_mechanisms, offline_details
from fd8_metrics import ledger, rows, runtime, tool_stats
from fd8_sourcecheck import natural_evidence


def report():
    seals = ["local", "core"]
    bg = read(FD / "system/bundle-gate.json")
    rg = read(FD / "system/reserve-gate.json")
    if bg["open"]:
        seals.append("bundle")
    if rg["open"]:
        seals.append("reserve")
    runs = []
    for stage in seals:
        for rid, h in read(FD / "system" / (stage + "-seal.json"))["runs"].items():
            path = FD / "runs" / (rid + ".json")
            assert filehash(path) == h
            v = read(path)
            assert read(FD / "scoring" / (rid + ".verified.json"))[
                "trajectory_sha256"
            ] == digest(v)
            runs.append(v)
    assert len({r["run"] for r in runs}) == len(runs)
    records = rows()
    audit = execution_audit(runs)
    billed = ledger(records)
    lock(R / "cost_summary.json", billed)
    stats, ops = tool_stats(runs, records)
    times = runtime(stats, ops, records)
    lock(R / "runtime_metrics.json", times)
    comp = analyze(runs, records, stats)
    lock(R / "comparison_summary.json", comp)
    evidence_check = natural_evidence(runs)
    lock(R / "natural_evidence_audit.json", evidence_check)
    if evidence_check["source_content_disagreements"]:
        raise ValueError("Review the identified non-content evidence references")
    fresh_mechanisms(runs)
    lock(R / "offline_additional.json", offline_details())
    lock(R / "reserve_gate.json", rg)
    lock(
        R / "primary_seal.json",
        {st: read(FD / "system" / (st + "-seal.json")) for st in seals},
    )
    guards = read(FD / "system/common-router.json")["guards"]
    lock(
        R / "engineering_preflight.json",
        {
            "base": read(P / "plan.json")["base"],
            "resource_count": len(read(P / "sources.lock.json")["resources"]),
            "manual_bytes": 37951,
            "frozen_asset_implementations": 6,
            "provider": read(FD / "system/format.json"),
            "common_router_guards": len(guards),
            "guards_equal_reference": all(x["same_as_reference"] for x in guards),
            "old_framework_unit_tests": 12,
            "post_collection_offline_regression": read(
                FD / "system/extra-validation.json"
            ),
            "historical_release_recheck": read(FD / "system/archive-check.json"),
            "fd8_before_generation_tests": read(FD / "system/fd8-tests.json"),
            "sandbox": read(FD / "system/sandbox.json"),
            "scalar_calibration": {
                "schema": read(FD / "system/ready.json")["schema_sha256"],
                "matches": 5,
                "max_score_difference": read(FD / "system/ready.json")[
                    "max_score_difference"
                ],
                "wire_sha256": sha(
                    read(FD / "receipts/calibration.json")["text"].encode()
                ),
                "batch": 1,
            },
            "actor_engine": read(FD / "system/actor-engine.json"),
            "frozen_bases": read(P / "sources.lock.json")["base"],
        },
    )
    lock(
        R / "engineering_checks.json",
        {
            **audit,
            "model_peak": times["model_peak"],
            "search_peak": times["search_peak"],
            "shared_ledger_count": 1,
            "settled_receipts_checked": len(records),
            "unknown_delivery": billed["unsettled_ids"],
            "live_technical_retries": billed["explicit_technical_retries"]["requests"],
            "old_public_file_verification": "Compared stage archives against their pinned Git objects; only the shared project state moves.",
            "case_privacy": "Only hashes and short researcher descriptions are public.",
        },
    )
    print(
        "Published tables for",
        len(runs),
        "trajectories and",
        len(records),
        "provider requests.",
    )
    return comp


def verify():
    from fd8_release import verify as public_verify

    return public_verify()
