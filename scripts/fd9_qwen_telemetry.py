"""Sample system-level capacity and retain intervals from actual wall clocks."""

import ctypes
import json
import threading
import time
from contextlib import contextmanager

from fd9_qwen_common import WORK, dump, utc
from fd9_qwen_retrieval import watch_sample


def commit_available():
    import psutil

    if not hasattr(ctypes, "windll"):
        return psutil.virtual_memory().available + psutil.swap_memory().free

    class Memory(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (k, ctypes.c_ulonglong)
            for k in (
                "total_phys",
                "avail_phys",
                "total_page",
                "avail_page",
                "total_virtual",
                "avail_virtual",
                "ext",
            )
        ]

    v = Memory()
    v.length = ctypes.sizeof(v)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(v)):
        raise OSError("GlobalMemoryStatusEx")
    return int(v.avail_page)


@contextmanager
def monitor(phase):
    import psutil

    name = f"telemetry-{phase}-{time.time_ns()}"
    dest = WORK / "system" / (name + ".jsonl")
    stop = threading.Event()
    metrics = {"samples": 0, "missed_samples": 0}

    def work():
        with dest.open("xb") as out:
            while not stop.is_set():
                try:
                    a = watch_sample()
                    a["commit_available"] = commit_available()
                    a["utc"] = utc()
                    mem = 0
                    for p in psutil.Process().children(recursive=True):
                        try:
                            mem += p.memory_info().rss
                        except (psutil.NoSuchProcess, psutil.AccessDenied):
                            pass
                    a["child_working_set_sum"] = mem
                    out.write((json.dumps(a) + "\n").encode())
                    out.flush()
                    for k in (
                        "ram_available",
                        "commit_available",
                        "vram_mib",
                        "swap_used",
                        "child_working_set_sum",
                        "gpu_percent",
                    ):
                        f = min if k in ("ram_available", "commit_available") else max
                        metrics[k] = f(a[k], metrics.get(k, a[k]))
                    metrics["samples"] += 1
                except (OSError, ValueError, psutil.Error):
                    metrics["missed_samples"] += 1
                stop.wait(3)

    t = threading.Thread(target=work, daemon=True)
    start = time.monotonic()
    now = utc()
    t.start()
    status = "ended"
    try:
        yield
    except BaseException:
        status = "interrupted"
        raise
    finally:
        stop.set()
        t.join()
        dump(
            WORK / "system" / (name + ".json"),
            {
                "phase": phase,
                "start_utc": now,
                "end_utc": utc(),
                "wall_s": time.monotonic() - start,
                "status": status,
                **metrics,
            },
        )
