"""Isolated paths for FD4. Historical receipts are read-only inputs."""

from common import LOCAL, ROOT, read
from fd3_paths import epoch, iso, now

__all__ = ["FD", "HIST", "OLD", "REPORT", "P", "epoch", "iso", "left", "now"]

OLD = LOCAL / "fd2"
HIST = LOCAL / "fd3"
FD = LOCAL / "fd4"
P = ROOT / "protocol/fd4"
REPORT = ROOT / "reports/fd4"


def left():
    if (FD / "system/closed.json").exists():
        return 0
    return epoch(read(P / "plan.json")["experiment_cutoff_utc"]) - now()
