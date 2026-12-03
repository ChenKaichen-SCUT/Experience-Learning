"""One genuine search calibration, schema verification and a single synthetic model probe."""

import asyncio
import time

from common import read
from fd4_http import format_probe
from fd4_paths import FD, HIST, P, left
from fd4_retrieve import calibrate


def preflight():
    while not all(
        p.exists() for p in (P / "api_schema.json", FD / "system/loaded.json")
    ):
        if left() <= 0:
            raise TimeoutError("No service or provider schema before cutoff")
        time.sleep(1)
    asyncio.run(calibrate())
    if not (FD / "system/format_ok.json").exists():
        format_probe()
    if read(FD / "system/provider.json") != read(HIST / "system/provider.json"):
        raise RuntimeError("Different provider deployment")


if __name__ == "__main__":
    preflight()
