"""Operate the frozen FD8 reader and scalar retriever, including placement calibration."""

import asyncio
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fd9_qwen_common import (
    HISTORY,
    LOCAL,
    ORIGINAL,
    ROOT,
    WORK,
    digest,
    dump,
    read,
    sha,
    utc,
)


def watch_sample():
    import psutil
    import subprocess

    row = subprocess.check_output(
        [
            "nvidia-smi",
            "--query-gpu=memory.used,utilization.gpu,pcie.link.gen.current,pcie.link.width.current",
            "--format=csv,noheader,nounits",
        ],
        text=True,
    )
    g = list(map(int, row.strip().split(", ")))
    return {
        "ram_available": psutil.virtual_memory().available,
        "swap_used": psutil.swap_memory().used,
        "vram_mib": g[0],
        "gpu_percent": g[1],
        "pcie_gen": g[2],
        "pcie_width": g[3],
    }


def references():
    refs = []
    used = set()

    def add(key, path):
        x = read(path)
        q = x["query"] if "query" in x else x["request"]["args"]["query"]
        if q in used:
            return
        used.add(q)
        refs.append((key, q, x["tool_str"] if "tool_str" in x else x["text"]))

    for path in sorted((LOCAL / "fd2/retrievals").glob("cal-*.json")):
        add(path.stem, path)
    for row in read(ROOT / "reports/runtime_audit/retriever_probe.json")["scalar"]:
        if len(refs) == 5:
            break
        key = row["receipt_alias"]
        add(key, LOCAL / "fd7/receipts" / (key + ".json"))
    assert len(refs) == 5
    return refs


@asynccontextmanager
async def service(cpu=False, storage=False):
    from fd7_service import command_env
    import fd7_service
    import psutil
    from experiment_runtime.service import scalar_service, listening
    from fd7_paths import VENDOR
    from experiment_runtime.scheduler import publish_bytes

    guard = WORK / "system" / ("child-storage" if storage else "child-import")
    bootstrap = b"from fd9_qwen_common import hermetic\nhermetic()\n"
    if storage:
        bootstrap += (
            b"from fd9_qwen_placement import configure_storage\nconfigure_storage()\n"
        )
    publish_bytes(guard / "sitecustomize.py", bootstrap)

    def guarded():
        args, env = command_env()
        env["PYTHONPATH"] = str(guard) + os.pathsep + env["PYTHONPATH"]
        if cpu:
            env["CUDA_VISIBLE_DEVICES"] = "-1"
        return args, env

    if not cpu and not storage:
        fd7_service.command_env = guarded
        try:
            async with scalar_service() as receipt:
                yield receipt
        finally:
            fd7_service.command_env = command_env
        return
    if listening():
        raise RuntimeError(
            "CPU placement calibration needs the experiment's retriever port free"
        )
    args, env = guarded()
    choice = "host-weights" if storage else "cpu"
    env["FD2_SERVICE_INFO"] = str(WORK / "system" / (choice + "-embedding-info.json"))
    with (WORK / "system" / (choice + "-embedding.log")).open("ab") as log:
        proc = await asyncio.create_subprocess_exec(
            *args, env=env, cwd=VENDOR, stdout=log, stderr=log
        )
        try:
            while not await asyncio.to_thread(listening):
                if proc.returncode is not None:
                    raise RuntimeError("CPU searcher exited during model load")
                await asyncio.sleep(0.3)
            info = read(Path(env["FD2_SERVICE_INFO"]))
            assert (
                info["index_rows"] == 100195
                and info["dimension"] == 4096
                and info["model_dtype"] == "torch.float16"
            )
            if storage:
                assert info["model_placement"] == {"cpu": 37, "0": 2}
            yield {"process_pid": proc.pid, "owned": True, "batch_size": 1}
        finally:
            if proc.returncode is None:
                try:
                    children = psutil.Process(proc.pid).children(recursive=True)
                except psutil.NoSuchProcess:
                    children = []
                for c in reversed(children):
                    try:
                        c.terminate()
                    except psutil.NoSuchProcess:
                        pass
                try:
                    proc.terminate()
                except ProcessLookupError:
                    pass
                await proc.wait()
                await asyncio.to_thread(psutil.wait_procs, children)


async def bench(cpu=False, storage=False):
    from fd6_search import client, retrieve
    from fd5_retrieve import visible_docs

    rows = []
    samples = []
    checks = []
    state = {"done": False}

    async def monitor():
        while not state["done"]:
            samples.append(await asyncio.to_thread(watch_sample))
            await asyncio.sleep(1)

    mon = asyncio.create_task(monitor())
    start = time.monotonic()
    error = None
    try:
        async with service(cpu, storage) as receipt:
            loaded = time.monotonic() - start
            async with client() as conn:
                checks = references()
                if storage:
                    for row in read(
                        ROOT / "reports/runtime_audit/retriever_probe.json"
                    )["scalar"]:
                        i = row["receipt_alias"]
                        o = read(LOCAL / "fd7/receipts" / (i + ".json"))
                        if i not in {x[0] for x in checks}:
                            checks.append((i, o["request"]["args"]["query"], o["text"]))
                for alias, q, text in checks:
                    t = time.monotonic()
                    a = await retrieve(conn, q)
                    duration = time.monotonic() - t
                    old = visible_docs(text)
                    rows.append(
                        {
                            "id": alias,
                            "query_sha256": sha(q.encode()),
                            "seconds": duration,
                            "exact_wire": a["text"] == text,
                            "old_sha256": sha(text.encode()),
                            "new_sha256": sha(a["text"].encode()),
                            "rank_match": [str(d["docid"]) for d in a["docs"]]
                            == [str(d["docid"]) for d in old],
                            "windows_match": [d["snippet"] for d in a["docs"]]
                            == [d["snippet"] for d in old],
                            "scores_match": [d["score"] for d in a["docs"]]
                            == [d["score"] for d in old],
                        }
                    )
    except Exception as exc:
        error = type(exc).__name__ + ": " + str(exc)[:220]
    finally:
        state["done"] = True
        await mon
    result = {
        "utc": utc(),
        "configuration": "CPU placement candidate"
        if cpu
        else "original scalar placement",
        "load_s": locals().get("loaded"),
        "wall_s": time.monotonic() - start,
        "error": error,
        "calibrations": rows,
        "all_exact": len(rows) == 5 and all(x["exact_wire"] for x in rows),
        "ram_available_min": min(x["ram_available"] for x in samples),
        "vram_used_peak_mib": max(x["vram_mib"] for x in samples),
        "swap_used_peak": max(x["swap_used"] for x in samples),
        "gpu_percent_peak": max(x["gpu_percent"] for x in samples),
        "loaded_pcie": [
            max(x["pcie_gen"] for x in samples),
            max(x["pcie_width"] for x in samples),
        ],
    }
    if storage:
        result["configuration"] = "GPU forward with decoder weights stored on host"
        result["all_exact"] = (
            len(rows) == len(checks)
            and len(rows) >= 5
            and all(x["exact_wire"] for x in rows)
        )
    dest = (
        WORK
        / "system"
        / (
            "retrieval-host-weights"
            if storage
            else "retrieval-cpu"
            if cpu
            else "retrieval-original"
        )
    )
    # Retain each attempt, including technical failures and zero completed queries.
    dest = dest.with_name(dest.name + "-" + str(time.time_ns()) + ".json")
    dump(dest, result)
    print(
        result["configuration"],
        len(rows),
        "exact",
        result["all_exact"],
        "load",
        result["load_s"],
        "error",
        error,
        flush=True,
    )
    return result


def pages():
    from fd4_tools import reader, page_of

    corpus, tok = reader()
    hist = LOCAL / "parallel_runs/fd8/receipts"
    checks = []
    for n in (9, 10):
        rec = read(hist / f"core-U03-H-u{n:02d}.json")
        a = rec["request"]["args"]
        source = corpus.get(a["docid"])
        part, more, span, _, _ = page_of(source, tok, a["page"])
        import json

        wire = json.dumps(
            {"docid": a["docid"], "page": a["page"], "text": part, "has_more": more},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        assert wire == rec["text"] and rec["ranges"][0]["chars"] == span
        checks.append(
            {
                "page": a["page"],
                "observed_sha256": sha(wire.encode()),
                "exact_wire": True,
            }
        )
    return checks


async def boundary_checks():
    from tokenizers import Tokenizer
    from fd6_search import client, retrieve

    tok = Tokenizer.from_file(str(LOCAL / "fd2/data/model/tokenizer.json"))
    ranked = []
    for f in sorted((HISTORY / "receipts").glob("S*-u*.json")):
        r = read(f)
        if r["request"]["name"] != "search" or not r["ok"]:
            continue
        q = r["request"]["args"]["query"]
        docs = r["docs"]
        ranked.append(
            (
                f,
                len(tok.encode(q, add_special_tokens=False).ids),
                abs(docs[3]["score"] - docs[4]["score"]),
            )
        )
    cases = (
        ("longest_archive_query", max(ranked, key=lambda x: x[1])),
        ("closest_ranks_four_five", min(ranked, key=lambda x: x[2])),
    )
    out = []
    async with client() as conn:
        for label, (f, n, margin) in cases:
            old = read(f)
            new = await retrieve(conn, old["request"]["args"]["query"])
            out.append(
                {
                    "boundary": label,
                    "event": f.stem,
                    "query_tokens_no_prefix": n,
                    "score_margin": margin,
                    "old_sha256": sha(old["text"].encode()),
                    "new_sha256": sha(new["text"].encode()),
                    "exact": new["text"] == old["text"],
                }
            )
    return out


class ToolHost:
    """Use the actual historical operator under the new namespace."""

    def __init__(self, rid, case, arm, phase, conn):
        from fd9_actor import menu
        from fd5_http import search_schema
        from fd6_runner import EMPTY

        self.id = rid
        self.case = case
        self.arm = "H"
        self.mcp = conn
        self.base = {"schemas": [search_schema()], "searches": 0}
        self.meta = {"case": case, "arm": arm, "run": rid, "phase": phase}
        self.assets = EMPTY
        self.used = 0
        self.turn = 0
        self.cap = 50
        self.seen = set()
        self.ops = []
        self.denials = []
        self.routes = []
        self.last_choice = {}
        self.schemas = menu()
        assert (
            digest(self.schemas)
            == read(ORIGINAL / "config.redacted.json")["schema_sha256"]
        )

    async def operate(self, *args):
        from fd7_runner import Run

        ident = self.id + f"-u{self.used + 1:02d}"
        previous = (WORK / "receipts" / (ident + ".json")).is_file()
        start = utc()
        result = await Run.operate(self, *args)
        p = WORK / "checkpoints" / (ident + ".time.json")
        if not p.exists():
            dump(
                p,
                {
                    "id": ident,
                    "start_utc": None if previous else start,
                    "end_utc": None if previous else utc(),
                    "historical_receipt_after_interruption": previous,
                    "seconds": result["seconds"],
                },
            )
        return result
