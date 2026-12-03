"""One live search plus two synthetic model messages including a real multi-turn tool envelope."""

import asyncio
import time

from common import LOCAL, dump, read
from fd5_http import format_probe
from fd5_paths import FD, P, epoch, iso, now
from fd5_retrieve import calibrate


def preflight():
    while not all(
        p.exists() for p in (P / "api_schema.json", FD / "system/loaded.json")
    ):
        if now() >= epoch(read(P / "plan.json")["setup_deadline_utc"]):
            raise TimeoutError("Preflight expired")
        time.sleep(0.4)
    asyncio.run(calibrate())
    if not (FD / "system/format_ok.json").exists():
        format_probe()
    import subprocess

    import psutil

    gpu = subprocess.check_output(
        [
            "nvidia-smi",
            "--query-gpu=name,memory.total,memory.free",
            "--format=csv,noheader",
        ],
        text=True,
    ).strip()
    dump(
        P / "provider_check.json",
        {
            "utc": iso(),
            "memory_available_bytes": psutil.virtual_memory().available,
            "gpu_after_service_load": gpu,
            "fd4_provider": read(LOCAL / "fd4/system/provider.json"),
            "actual_provider": read(FD / "system/provider.json"),
            "probe_http": 2,
            "synthetic_searches_executed": 0,
        },
    )


if __name__ == "__main__":
    preflight()
