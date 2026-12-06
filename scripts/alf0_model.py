"""Pinned one-slot llama.cpp for ALF0, no provider integration."""

import os
import re
import subprocess
import threading
import time
from contextlib import contextmanager

import psutil
import requests

from alf0_common import ROOT, W, encode, filehash, now, read, save, sha
from experiment_runtime.scheduler import publish_bytes
from fd9_qwen_common import hermetic
from fd9_qwen_model import ALIAS, PORT, server_request

BINARY = ROOT / ".local/tools/llama.cpp/b12977/llama-server.exe"
WEIGHTS = ROOT / ".local/models/qwen3-8b/Qwen3-8B-Q4_K_M.gguf"
BASE_LOCK = ROOT / "protocol/fd9_qwen/model.lock.json"
SAMPLING = dict(
    temperature=0.7,
    top_p=0.8,
    top_k=20,
    min_p=0,
    chat_template_kwargs={"enable_thinking": False},
)
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def post(path, obj):
    resp = server_request(path, encode(obj))
    resp.raise_for_status()
    return resp.json()


def listeners():
    return [
        c
        for c in psutil.net_connections("tcp")
        if c.status == psutil.CONN_LISTEN and c.laddr.port in (18081, PORT)
    ]


def hardware():
    output = subprocess.check_output(
        [
            "nvidia-smi",
            "--query-gpu=memory.used,utilization.gpu,pcie.link.gen.current,pcie.link.width.current",
            "--format=csv,noheader,nounits",
        ],
        text=True,
        creationflags=FLAGS,
    ).strip()
    v, g, gen, width = map(int, output.split(","))
    mem = psutil.virtual_memory()
    sw = psutil.swap_memory()
    return dict(
        utc=now(),
        vram_mib=v,
        gpu_pct=g,
        pcie_gen=gen,
        pcie_width=width,
        ram_available=mem.available,
        ram_used=mem.used,
        ram_total=mem.total,
        pagefile_used=sw.used,
        cpu_pct=psutil.cpu_percent(),
    )


def attest():
    lock = read(BASE_LOCK)
    assert filehash(WEIGHTS) == lock["model"]["artifacts"][0]["sha256"]
    for name, h in lock["model"]["binaries"].items():
        assert filehash(BINARY.parent / name) == h
    return lock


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


class Technical(Exception):
    pass


def generate(folder, ident, messages, actual_seed, context):
    """A persisted response may be reused; an in-doubt dispatch is never resampled."""
    folder.mkdir(parents=True, exist_ok=True)
    req_path = folder / (ident + ".request.json")
    res_path = folder / (ident + ".response.json")
    record = folder / (ident + ".meta.json")
    base = dict(
        model=ALIAS,
        messages=messages,
        stream=False,
        cache_prompt=True,
        seed=actual_seed,
        **SAMPLING,
    )
    if record.exists():
        meta = read(record)
        stored = read(req_path)
        assert (
            all(stored[k] == v for k, v in base.items())
            and stored["max_tokens"] == context - meta["counted"] - 1
        )
        assert (
            filehash(res_path) == meta["response_sha256"]
            and filehash(req_path) == meta["request_sha256"]
        )
        return read(res_path), meta
    if (folder / (ident + ".dispatch.json")).exists():
        raise Technical("uncertain_model_dispatch")
    counted = post("/v1/chat/completions/input_tokens", base)["input_tokens"]
    if counted + 1 >= context:
        raise Technical("context_unknown")
    base["max_tokens"] = context - counted - 1
    raw = encode(base)
    writing = time.perf_counter()
    publish_bytes(req_path, raw)
    start = now()
    save(
        folder / (ident + ".dispatch.json"),
        dict(start_utc=start, request_sha256=sha(raw)),
    )
    request_write = time.perf_counter() - writing
    t = time.perf_counter()
    response = server_request("/v1/chat/completions", raw)
    http = time.perf_counter() - t
    writing = time.perf_counter()
    publish_bytes(res_path, response.content)
    response_write = time.perf_counter() - writing
    if response.status_code != 200:
        raise Technical("local_http_" + str(response.status_code))
    data = response.json()
    if data.get("model") != ALIAS or len(data.get("choices", [])) != 1:
        raise Technical("model_identity_or_transport")
    choice = data["choices"][0]
    if choice.get("finish_reason") == "length":
        raise Technical("context_unknown")
    if choice.get("finish_reason") not in ("stop", "tool_calls"):
        raise Technical("nonstandard_finish")
    if choice["message"].get("reasoning_content"):
        raise Technical("nonthinking_channel_changed")
    assert data["usage"]["prompt_tokens"] == counted
    meta = dict(
        id=ident,
        seed=actual_seed,
        counted=counted,
        start_utc=start,
        end_utc=now(),
        http_s=http,
        request_sha256=sha(raw),
        response_sha256=filehash(res_path),
        usage=data["usage"],
        timings=data["timings"],
        finish=choice["finish_reason"],
        remote_model_requests=0,
        request_and_dispatch_write_s=request_write,
        response_write_s=response_write,
    )
    save(record, meta)
    return data, meta
