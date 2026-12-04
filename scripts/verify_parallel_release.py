"""Verify published performance, historical equality, failure coverage and source hashes offline."""

import argparse
import hashlib
import json
import sys
import unittest
from time import monotonic

from common import ROOT, read

OUT = ROOT / "reports/parallel_runtime"


def collect_unit_results():
    suite = unittest.defaultTestLoader.discover(
        str(ROOT / "tests"), pattern="test_parallel_runtime.py"
    )

    class Observed(unittest.TextTestResult):
        def startTestRun(self):
            super().startTestRun()
            self.passed = []

        def addSuccess(self, test):
            super().addSuccess(test)
            self.passed.append(test.id())

    start = monotonic()
    result = unittest.TextTestRunner(resultclass=Observed, verbosity=1).run(suite)
    if not result.wasSuccessful() or result.skipped:
        raise RuntimeError("Engineering checks did not all execute and pass")
    write(
        "unit-tests.json",
        {
            "passed": result.passed,
            "tests_run": result.testsRun,
            "wall_seconds": round(monotonic() - start, 4),
            "paid_requests": 0,
        },
    )


def write(name, payload):
    (OUT / name).write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf8",
        newline="\n",
    )


def verify():
    result = {}
    for name, scale in (
        ("pair", 1),
        ("cohort", 1),
        ("learning", 0.04),
        ("transfer", 0.015),
    ):
        a, b = [read(OUT / f"{name}-{s}.json") for s in ("serial", "parallel")]
        assert (
            a["api_limit"] == 1
            and b["api_limit"] == 4
            and a["session_limit"] == 1
            and b["session_limit"] == 2
        )
        assert (
            a["mode"] == b["mode"] == name
            and a["delay_scale"] == b["delay_scale"] == scale
        )
        for field in (
            "archive_http",
            "simulated_provider_tokens",
            "verified_operations",
            "verified_trajectories",
            "session_asset_hashes",
            "ledger_semantics_sha256",
            "unobserved_suffixes",
            "paid_requests",
            "charged",
        ):
            assert a[field] == b[field], (name, field)
        assert a["paid_requests"] == a["charged"] == 0 and not a["unobserved_suffixes"]
        assert a["peak"]["search"] == b["peak"]["search"] == 1
        assert a["peak"]["api"] == 1 and b["peak"]["api"] <= 4
        if name in ("learning", "cohort"):
            assert a["peak"]["session"] == 1 and b["peak"]["session"] == 2
        result[name] = {
            "historical_latency_scale": scale,
            "serial_s": a["wall_seconds"],
            "parallel_s": b["wall_seconds"],
            "speedup": round(a["wall_seconds"] / b["wall_seconds"], 3),
            "historical_http": a["archive_http"],
            "tool_operations": a["verified_operations"],
            "matched_trajectories": len(a["verified_trajectories"]),
            "matched_session_assets": len(a["session_asset_hashes"]),
            "historical_tokens": a["simulated_provider_tokens"],
            "compared_ledger_sha256": a["ledger_semantics_sha256"],
            "parallel_peak": b["peak"],
        }
    guards = read(OUT / "guards.json")["guards"]
    assert len(guards) == 24 and all(x["same_as_reference"] for x in guards)
    incidents = {
        x["id"]: [x["old_dispatches"], x["common_dispatches"], x["matched"]]
        for x in guards
        if x["id"] in ("F04", "F05", "N02")
    }
    assert incidents == {"F04": [0, 3, 3], "F05": [0, 2, 2], "N02": [0, 1, 1]}
    common = read(OUT / "common-pairs.json")
    common_serial = read(OUT / "common-pairs-serial.json")
    for key in (
        "verified_trajectories",
        "unobserved_suffixes",
        "ledger_semantics_sha256",
        "archive_http",
    ):
        assert common[key] == common_serial[key]
    assert (
        len(common["verified_trajectories"]) == 16
        and len(common["unobserved_suffixes"]) == 4
    )
    assert not set(common["verified_trajectories"]) & set(common["unobserved_suffixes"])
    recovery = read(OUT / "recovery.json")
    assert len(recovery["recovery"]["interrupted_after_first_provider_reply"]) == 3
    assert recovery["recovery"]["duplicate_model_dispatches_after_resume"] == 0
    gates = read(OUT / "scheduling-contract.json")
    assert (
        gates["closed_gate_starts"] == 0
        and gates["held_jobs"] == 24
        and gates["scores_after_full_seal"] == 4
    )
    search = read(OUT / "scalar-mcp.json")
    orig = {
        v["id"]: v
        for line in (ROOT / "reports/fd7/tool_calls.redacted.jsonl")
        .read_bytes()
        .splitlines()
        for v in [json.loads(line)]
    }
    assert (
        search["second_attachment_reused_pid"]
        and search["unique_servers"]
        == search["batch_size"]
        == search["peak_active_scalar_queries"]
        == 1
    )
    assert len(search["queries"]) == 2 and all(
        orig[v["id"]]["visible_sha256"] == v["full_wire_sha256"]
        for v in search["queries"]
    )
    hw = read(OUT / "pcie.json")
    for v in hw["directions"].values():
        assert (
            v["link_samples_gen_width_maxgen_maxwidth"]
            and v["median_GB_per_second"] > 0
        )
    tests = read(OUT / "unit-tests.json")
    assert tests["tests_run"] == len(set(tests["passed"])) and tests["tests_run"] >= 12
    files = [
        *OUT.glob("*.json"),
        OUT / "README.md",
        ROOT / "patches/runtime/parallel-host.patch",
        *sorted((ROOT / "scripts/experiment_runtime").glob("*.py")),
        *(
            ROOT / "scripts" / n
            for n in (
                "parallel_experiment.py",
                "verify_parallel_runtime.py",
                "check_parallel_gates.py",
                "check_parallel_search.py",
                "pcie_probe.py",
                "verify_parallel_release.py",
            )
        ),
        ROOT / "tests/test_parallel_runtime.py",
    ]
    hashes = {
        p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(files)
        if p.name != "summary.json"
    }
    return {
        "scenarios": result,
        "original_offline_faults": incidents,
        "common_pairs_full": 16,
        "common_pairs_missing_suffix": 4,
        "tests_passed": tests["tests_run"],
        "new_paid_requests": 0,
        "new_api_cost": 0,
        "files_sha256": hashes,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-tests", action="store_true")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    if args.capture_tests:
        collect_unit_results()
    if args.write:
        write("summary.json", verify())
    elif not args.capture_tests:
        if read(OUT / "summary.json") != verify():
            sys.exit("Published engineering results or source files differ")
        print(
            "Verified four serial/parallel comparisons, recovery, common routing, live scalar retrieval, PCIe and source hashes."
        )
