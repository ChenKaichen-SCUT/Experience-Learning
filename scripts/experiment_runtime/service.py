"""Attach to the original scalar deployment, or temporarily own one server for an entire run."""

import asyncio
import socket
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import psutil
from common import LOCAL, ROOT, read

from .scheduler import current, immutable

PORT = 18081


def listening():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.3)
        return probe.connect_ex(("127.0.0.1", PORT)) == 0


def identify(args, env):
    listeners = {
        c.pid
        for c in psutil.net_connections("tcp")
        if c.status == psutil.CONN_LISTEN
        and c.laddr.port == PORT
        and c.laddr.ip in ("127.0.0.1", "0.0.0.0", "::")
    }
    if len(listeners) != 1 or None in listeners:
        raise RuntimeError("Cannot identify a unique local retriever")
    pid = listeners.pop()
    process = psutil.Process(pid)
    actual = process.cmdline()
    # Windows venv launchers can differ at argv[0]. All arguments from the service script onwards must match.
    script = next(i for i, arg in enumerate(args) if arg.endswith("mcp_server.py"))
    if actual[-len(args[script:]) :] != args[script:]:
        raise RuntimeError(
            "The listening endpoint has a different search configuration"
        )
    actual_env = process.environ()
    for k in (
        "ATTN_IMPL",
        "FD2_CORPUS_DIR",
        "FD2_SNIPPET_TOKENIZER",
        "OMP_NUM_THREADS",
        "MKL_NUM_THREADS",
    ):
        if actual_env.get(k) != env[k]:
            raise RuntimeError("Search service environment mismatch: " + k)
    info = Path(actual_env["FD2_SERVICE_INFO"]).resolve()
    if not info.is_relative_to(LOCAL.resolve()):
        raise RuntimeError("Search completion receipt is outside the study workspace")
    return pid, read(info)


@asynccontextmanager
async def scalar_service():
    from fd7_paths import VENDOR
    from fd7_service import command_env

    rt = current()
    args, env = command_env()
    system = rt.directory / "system"
    system.mkdir(parents=True, exist_ok=True)
    owned = None
    log = None
    try:
        if not await asyncio.to_thread(listening):
            token = uuid4().hex
            env["FD2_SERVICE_INFO"] = str(system / ("process-" + token + ".json"))
            log = (system / ("process-" + token + ".log")).open("wb")
            owned = await asyncio.create_subprocess_exec(
                *args, env=env, cwd=VENDOR, stdout=log, stderr=asyncio.subprocess.STDOUT
            )
            while not await asyncio.to_thread(listening):
                if owned.returncode is not None:
                    raise RuntimeError(
                        "Retriever exited during startup; see " + log.name
                    )
                await asyncio.sleep(0.25)
        pid, info = await asyncio.to_thread(identify, args, env)
        if owned:
            children = psutil.Process(owned.pid).children(recursive=True)
            if pid not in {owned.pid, *(p.pid for p in children)}:
                raise RuntimeError(
                    "Another process claimed the retrieval port during startup"
                )
        contract = {k: v for k, v in info.items() if k != "loaded_utc"}
        old = read(ROOT / "reports/fd7/engineering_checks.json")[
            "retriever_calibration"
        ]["retriever"]
        if contract != {k: v for k, v in old.items() if k != "loaded_utc"}:
            raise RuntimeError(
                "Running index/model placement differs from the calibrated FD7 deployment"
            )
        immutable(system / "scalar_contract.json", contract)
        if not (system / "loaded.json").exists():
            immutable(system / "loaded.json", info)
        yield {
            "process_pid": pid,
            "owned": owned is not None,
            "index_rows": info["index_rows"],
            "batch_size": 1,
        }
    finally:
        if owned is not None and owned.returncode is None:
            # Only processes descended from this exact Popen handle are eligible for cleanup.
            try:
                children = psutil.Process(owned.pid).children(recursive=True)
            except psutil.NoSuchProcess:
                children = []
            for child in reversed(children):
                try:
                    child.terminate()
                except psutil.NoSuchProcess:
                    pass
            try:
                owned.terminate()
            except ProcessLookupError:
                pass
            await owned.wait()
            await asyncio.to_thread(psutil.wait_procs, children)
        if log is not None:
            log.close()
