"""Frozen ALF0 server lifecycle, scoped telemetry directory and added GPU temperature.
Model HTTP, identity and generation are imported unchanged from ALF0.
"""

import os
import re
import subprocess
import threading
import time
from contextlib import contextmanager
import psutil
import requests
from alf0_model import (
    ALIAS,
    BASE_LOCK,
    BINARY,
    FLAGS,
    PORT,
    WEIGHTS,
    hermetic,
    listeners,
    server_request,
)
from alf1_common import W, filehash, now, read, save, sha


def hardware():
    output = subprocess.check_output(
        [
            "nvidia-smi",
            "--query-gpu=memory.used,utilization.gpu,pcie.link.gen.current,pcie.link.width.current,temperature.gpu",
            "--format=csv,noheader,nounits",
        ],
        text=True,
        creationflags=FLAGS,
    ).strip()
    v, g, gen, width, temperature = map(int, output.split(","))
    mem = psutil.virtual_memory()
    sw = psutil.swap_memory()
    return dict(
        utc=now(),
        vram_mib=v,
        gpu_pct=g,
        gpu_temperature_c=temperature,
        pcie_gen=gen,
        pcie_width=width,
        ram_available=mem.available,
        ram_used=mem.used,
        ram_total=mem.total,
        pagefile_used=sw.used,
        cpu_pct=psutil.cpu_percent(),
    )


@contextmanager
def server(label, layers, context):
    hermetic()
    if listeners():
        raise RuntimeError("A generator or retriever already owns the pinned port")
    args = [
        str(BINARY),
        "-m",
        str(WEIGHTS),
        "--host",
        "127.0.0.1",
        "--port",
        str(PORT),
        "--alias",
        ALIAS,
        "--offline",
        "--jinja",
        "--reasoning-format",
        "deepseek",
        "--verbosity",
        "4",
        "--parallel",
        "1",
        "--ctx-size",
        str(context),
        "--n-gpu-layers",
        str(layers),
        "--cache-type-k",
        "q8_0",
        "--cache-type-v",
        "q8_0",
        "--flash-attn",
        "on",
        "--threads",
        "8",
        "--threads-batch",
        "8",
        "--batch-size",
        "512",
        "--ubatch-size",
        "128",
        "--no-context-shift",
        "--fit",
        "off",
        "--cache-ram",
        "0",
        "--temp",
        "0.7",
        "--top-p",
        "0.8",
        "--top-k",
        "20",
        "--min-p",
        "0",
    ]
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("LLAMA_")
        and not any(a in k.upper() for a in ("KEY", "PROXY", "TOKEN", "SECRET"))
    }
    env.update(LLAMA_ARG_OFFLINE="1", HF_HUB_OFFLINE="1", NO_PROXY="127.0.0.1")
    log = W / "system" / f"{label}-{time.time_ns()}"
    log.parent.mkdir(parents=True, exist_ok=True)
    samples = []
    stop = threading.Event()
    monitor = []

    def collect():
        while not stop.is_set():
            try:
                row = hardware()
                if monitor:
                    row["generator_rss_bytes"] = monitor[0].memory_info().rss
                    row["generator_cpu_pct"] = monitor[0].cpu_percent()
                samples.append(row)
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
            stop.wait(0.8)

    th = threading.Thread(target=collect, daemon=True)
    start = time.perf_counter()
    th.start()
    with log.with_suffix(".log").open("wb") as fout:
        proc = subprocess.Popen(
            args,
            cwd=BINARY.parent,
            stdout=fout,
            stderr=subprocess.STDOUT,
            env=env,
            creationflags=FLAGS,
        )
        monitor.append(psutil.Process(proc.pid))
        info = dict(
            label=label,
            layers_requested=layers,
            context=context,
            start_utc=now(),
            args=args,
        )
        try:
            while proc.poll() is None:
                try:
                    if server_request("/health").ok:
                        break
                except requests.RequestException:
                    pass
                time.sleep(0.25)
            if proc.poll() is not None:
                raise RuntimeError("Model startup failed, " + log.name)
            bound = listeners()
            assert (
                len(bound) == 1
                and bound[0].pid == proc.pid
                and bound[0].laddr.ip == "127.0.0.1"
            )
            props = server_request("/props").json()
            assert (
                sha(props["chat_template"].encode())
                == read(BASE_LOCK)["template_sha256"]
            )
            assert [s["n_ctx"] for s in server_request("/slots").json()] == [context]
            assert any(
                m["id"] == ALIAS for m in server_request("/v1/models").json()["data"]
            )
            text = log.with_suffix(".log").read_text(encoding="utf8", errors="replace")
            match = re.search(r"offloaded (\d+)/(\d+) layers to GPU", text)
            assert match
            info.update(
                load_s=time.perf_counter() - start,
                offloaded=int(match[1]),
                total_layers=int(match[2]),
                output_layer_offloaded="offloading output layer to GPU" in text,
                defaults=props.get("default_generation_settings", {}).get("params", {}),
            )
            if layers == 99:
                assert (
                    info["offloaded"] == info["total_layers"]
                    and info["output_layer_offloaded"]
                )
            yield info
        finally:
            stop.set()
            th.join(timeout=10)
            proc.terminate()
            proc.wait(timeout=60)
            info.update(
                end_utc=now(),
                samples=samples,
                log_sha256=filehash(log.with_suffix(".log")),
            )
            save(log.with_suffix(".json"), info)
