"""Measure host/device bandwidth and negotiated PCIe links without loading FINDER."""

import argparse
import json
import statistics
import subprocess
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

TOPOLOGY = """
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$board = Get-CimInstance Win32_BaseBoard | Select-Object -First 1 Manufacturer,Product
$slots = @(Get-CimInstance Win32_SystemSlot | Select-Object SlotDesignation,CurrentUsage)
$node = Get-PnpDevice -Class Display -PresentOnly | Where-Object FriendlyName -match 'NVIDIA' | Select-Object -First 1
$nodes = @(for($i=0; $i -lt 3 -and $node; $i++) {
    $props = Get-PnpDeviceProperty -InstanceId $node.InstanceId
    $out = [ordered]@{name=$node.FriendlyName}
    foreach($p in $props | Where-Object KeyName -match 'LocationInfo|CurrentLinkWidth|CurrentLinkSpeed|MaxLinkWidth|MaxLinkSpeed') {
        $out[$p.KeyName] = $p.Data
    }
    [PSCustomObject]$out
    $pidKey = ($props | Where-Object KeyName -eq 'DEVPKEY_Device_Parent').Data
    if(!$pidKey) { break }
    $node = Get-PnpDevice -InstanceId $pidKey -ErrorAction SilentlyContinue
})
[PSCustomObject]@{board=$board;slots=$slots;device_path=$nodes} | ConvertTo-Json -Depth 5 -Compress
"""


def link():
    fields = "pcie.link.gen.current,pcie.link.width.current,pcie.link.gen.max,pcie.link.width.max"
    output = subprocess.check_output(
        [
            "nvidia-smi",
            "--id=0",
            "--query-gpu=" + fields,
            "--format=csv,noheader,nounits",
        ],
        text=True,
    )
    return list(map(int, output.strip().split(",")))


def sample_link(stop, samples):
    while not stop.is_set():
        samples.append(link())
        stop.wait(0.15)


def measure():
    import torch

    topology = json.loads(
        subprocess.check_output(["powershell", "-NoProfile", "-Command", TOPOLOGY])
    )
    before = link()
    size = 64 * 2**20
    host = torch.empty(size, dtype=torch.uint8, pin_memory=True).fill_(17)
    device = torch.empty_like(host, device="cuda:0")
    results = {}
    for direction, target, source in (("h2d", device, host), ("d2h", host, device)):
        target.copy_(source, non_blocking=True)
        torch.cuda.synchronize()
        samples = []
        durations = []
        stop = threading.Event()

        thread = threading.Thread(target=sample_link, args=(stop, samples))
        thread.start()
        try:
            for _ in range(5):
                started = time.perf_counter()
                for _ in range(16):
                    target.copy_(source, non_blocking=True)
                torch.cuda.synchronize()
                durations.append(time.perf_counter() - started)
        finally:
            stop.set()
            thread.join()
        if not samples:
            raise RuntimeError("Missing in-load PCIe samples")
        results[direction] = {
            "copies_per_block": 16,
            "seconds_per_block": durations,
            "median_GB_per_second": (16 * size / 1e9) / statistics.median(durations),
            "link_samples_gen_width_maxgen_maxwidth": samples,
        }
    return {
        "utc": datetime.now(UTC).isoformat(),
        "pinned_bytes": size,
        "gpu": torch.cuda.get_device_name(0),
        "topology": topology,
        "before_load": before,
        "directions": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    path = parser.parse_args().output
    record = measure()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(record, indent=2, ensure_ascii=False) + "\n",
        encoding="utf8",
        newline="\n",
    )
