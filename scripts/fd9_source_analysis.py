"""Analyze sealed source runs and, once frozen, their learned asset."""

from fd9_common import FD, P, R, ledger_rows, lock, read, source_seal, verified_asset
from fd9_evidence import source_audit
from fd9_learning_report import learning_tables
from fd9_manual_audit import compare_manuals
from fd9_metrics import tool_metrics
from fd9_results import pair_inventory, trajectory_rows


def main():
    source_seal()
    records = [r for r in ledger_rows() if r.get("case", "").startswith("S")]
    assert all(r["status"] in ("ok", "rejected") for r in records)
    runs = [read(p) for p in sorted((FD / "runs").glob("S*.json"))]
    stats, _, _ = tool_metrics(runs, records, destination=None)
    source, _ = trajectory_rows(runs, stats, source_only=True)
    inventory = pair_inventory(source)
    source_audit(source, inventory)
    if (P / "asset_freeze.json").is_file():
        verified_asset()
        lock(R / "learning_summary.json", learning_tables())
        compare_manuals()
    print("Sealed source attempts", len(runs), "of", len(source), "slots")


if __name__ == "__main__":
    main()
