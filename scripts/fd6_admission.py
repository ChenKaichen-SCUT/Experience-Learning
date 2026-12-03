"""Quiesce new reservations for a recorded controller repair without disturbing in-flight receipts."""

from fd6_control import db, rows
from fd6_paths import FD, immutable, utc


def pause():
    with db(True) as cx:
        cx.execute(
            "CREATE TRIGGER IF NOT EXISTS fd6_pause_admission BEFORE INSERT ON records BEGIN SELECT RAISE(ABORT, 'FD6 controller maintenance before dispatch'); END"
        )
    path = FD / "system/controller_correction.json"
    if not path.exists():
        immutable(
            path,
            {
                "utc": utc(),
                "reason": "Neutral technical correction before held cases",
                "issues": [
                    "restricted namespace on search-only source",
                    "ordinary exception type name denied in isolated code",
                    "validate misaddressed evidence quotes by exact occurrence",
                ],
            },
        )


def resume():
    with db(True) as cx:
        cx.execute("DROP TRIGGER IF EXISTS fd6_pause_admission")


if __name__ == "__main__":
    import sys

    (pause if sys.argv[1] == "pause" else resume)()
    print(
        [
            (r["id"], r["status"])
            for r in rows()
            if r["status"] in ("reserved", "unsettled")
        ]
    )
