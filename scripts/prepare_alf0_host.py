"""Capture the standalone host prerequisites used by ALF0. No model generation."""

import psutil

from alf0_common import W, read, save
from alf0_model import attest, hardware, listeners


def inspect():
    attest()
    if listeners():
        raise RuntimeError("Close or release the occupied experimental ports first")
    path = W / "install/host-preflight.json"
    if not path.exists():
        save(
            path,
            dict(
                hardware=hardware(),
                free_bytes={
                    drive: psutil.disk_usage(drive + ":/").free for drive in "CDE"
                },
                logical_cpu=psutil.cpu_count(),
                physical_cpu=psutil.cpu_count(logical=False),
                active_experiment_ports=0,
            ),
        )
    print(
        "Verified existing GGUF and pinned binaries; baseline total RAM bytes:",
        read(path)["hardware"]["ram_total"],
    )


if __name__ == "__main__":
    inspect()
