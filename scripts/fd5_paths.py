"""Stage-isolated FD5 paths and wall-clock limits."""

from common import LOCAL, ROOT, read
from fd3_paths import epoch, iso, now

__all__ = ["FD", "OLD", "REPORT", "P", "epoch", "iso", "left", "now"]
FD = LOCAL / "fd5"
OLD = LOCAL / "fd2"
P = ROOT / "protocol/fd5"
REPORT = ROOT / "reports/fd5"


def left(account="main"):
    if (FD / "system/closed.json").exists():
        return 0
    return (
        epoch(
            read(P / "plan.json")[
                "main_deadline_utc" if account == "main" else "experiment_cutoff_utc"
            ]
        )
        - now()
    )
