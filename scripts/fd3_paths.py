"""Isolated stage paths and the monotonic scheduling clock."""

import time
from datetime import UTC, datetime

from common import LOCAL, ROOT, read

FD = LOCAL / "fd3"
OLD = LOCAL / "fd2"
P = ROOT / "protocol/fd3"
REPORT = ROOT / "reports/fd3"
BASE = "ce7bc89c76c2e0d80dc89ab389d057d3d0c00e18"
WALL = time.time()
MONO = time.monotonic()


def now():
    return max(time.time(), WALL + time.monotonic() - MONO)


def iso(t=None):
    return datetime.fromtimestamp(now() if t is None else t, UTC).isoformat()


def epoch(s):
    return datetime.fromisoformat(s).timestamp()


def phase():
    return read(FD / "system/phase.json")


def left():
    return (
        min(
            epoch(phase()["end_utc"]),
            epoch(read(P / "plan.json")["experiment_cutoff_utc"]),
        )
        - now()
    )
