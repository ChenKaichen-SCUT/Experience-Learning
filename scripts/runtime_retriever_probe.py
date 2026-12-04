"""A local retrieval-only probe. Reads archived queries, never starts an actor or an HTTP endpoint."""

import argparse
import hashlib
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / ".local/fd2"
WORK = ROOT / ".local/runtime_audit"
OUT = ROOT / "reports/runtime_audit"
SERVER = ROOT / "vendor/finder/third_party/BrowseComp-Plus/searcher"


def read(p):
    return json.loads(p.read_bytes())


def setup():
    for p in (WORK, WORK / "hf", WORK / "offload", OUT):
        p.mkdir(exist_ok=True, parents=True)
    for p in (OLD / "extras", OLD / "tevatron/src", SERVER, ROOT / "vendor/finder/src"):
        sys.path.insert(0, str(p))
    os.environ.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HOME=str(WORK / "hf"),
        ATTN_IMPL="sdpa",
        FD2_CORPUS_DIR=str(OLD / "data/corpus/data"),
        FD2_OFFLOAD_DIR=str(WORK / "offload"),
        FD2_SERVICE_INFO=str(WORK / "loaded.json"),
        TOKENIZERS_PARALLELISM="false",
        OMP_NUM_THREADS="4",
        MKL_NUM_THREADS="4",
        HF_HUB_DISABLE_PROGRESS_BARS="1",
    )


def summaries(values):
    return (
        {
            "n": len(values),
            "min": min(values),
            "median": statistics.median(values),
            "max": max(values),
        }
        if values
        else {"n": 0}
    )


def selected_queries(tokenizer, prefix):
    rows = {}
    for p in sorted((ROOT / ".local/fd7/receipts").glob("*.json")):
        z = read(p)
        req = z.get("request", {})
        if req.get("name") == "search" and z["ok"]:
            q = req["args"]["query"]
            rows.setdefault(q, (q, p.stem, z["docs"]))
    ordered = sorted(
        rows.values(), key=lambda x: (len(tokenizer(prefix + x[0])["input_ids"]), x[1])
    )
    return [ordered[round((len(ordered) - 1) * f)] for f in (0.2, 0.4, 0.6, 0.8)]


def run_probe():
    setup()
    import psutil
    import torch
    from searchers.faiss_searcher import FaissSearcher
    from transformers import AutoTokenizer

    parser = argparse.ArgumentParser()
    FaissSearcher.parse_args(parser)
    args = parser.parse_args(
        [
            "--index-path",
            str(OLD / "data/index/qwen3-embedding-8b/corpus.shard*.pkl"),
            "--model-name",
            str(OLD / "data/model"),
            "--normalize",
            "--pooling",
            "eos",
            "--torch-dtype",
            "float16",
        ]
    )
    stop = threading.Event()
    phase = ["load"]
    samples = defaultdict(list)

    def watch():
        psutil.cpu_percent()
        while not stop.is_set():
            tag = phase[0]
            proc = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=utilization.gpu,memory.used,pcie.link.width.current,pcie.link.gen.current",
                    "--format=csv,noheader,nounits",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            if proc.returncode == 0:
                parts = proc.stdout.strip().split(", ")
                if (
                    len(parts) == 4
                    and all(v.strip().isdigit() for v in parts)
                    and tag == phase[0]
                ):
                    samples[tag].append(
                        [
                            *map(int, parts),
                            psutil.cpu_percent(),
                            round(psutil.virtual_memory().available / 2**30, 2),
                        ]
                    )
            stop.wait(0.32)

    sampler = threading.Thread(target=watch, daemon=True)
    sampler.start()
    try:
        tick = time.perf_counter()
        s = FaissSearcher(args)
        snip = AutoTokenizer.from_pretrained(
            str(OLD / "data/tokenizer"), local_files_only=True
        )
        incoming = selected_queries(s.tokenizer, args.task_prefix)
        load = time.perf_counter() - tick

        def visible(hits):
            final = []
            for h in hits:
                txt = h["text"]
                tok = snip.encode(txt, add_special_tokens=False)
                window = (
                    snip.decode(tok[:512], skip_special_tokens=True)
                    if len(tok) > 512
                    else txt
                )
                final.append(
                    {"docid": h["docid"], "score": h["score"], "snippet": window}
                )
            return final

        def check(v, w):
            return {
                "ids_equal": [r["docid"] for r in v] == [r["docid"] for r in w],
                "windows_equal": [r["snippet"] for r in v] == [r["snippet"] for r in w],
                "exact_all_fields": v == w,
                "max_score_difference": max(
                    abs(x["score"] - y["score"]) for x, y in zip(v, w)
                ),
            }

        phase[0] = "warmup"
        t = time.perf_counter()
        warm = visible(s.search(incoming[0][0], 5))
        warm_seconds = time.perf_counter() - t
        # Scalar measurements run the actual deployed scalar method, including canonical window construction.
        single = []
        refs = []
        phase[0] = "native_scalar"
        for q, ident, old in incoming:
            t = time.perf_counter()
            hits = visible(s.search(q, 5))
            elapsed = time.perf_counter() - t
            refs.append(hits)
            single.append(
                {
                    "receipt_alias": ident,
                    "query_hash": hashlib.sha256(q.encode()).hexdigest(),
                    "tokens_with_prefix": len(
                        s.tokenizer(args.task_prefix + q)["input_ids"]
                    ),
                    "seconds": elapsed,
                    "versus_historical": check(hits, old),
                }
            )

        def batch(items):
            stages = {}
            t = time.perf_counter()
            inp = s.tokenizer(
                [args.task_prefix + x[0] for x in items],
                padding=True,
                truncation=True,
                max_length=args.max_length,
                return_tensors="pt",
            )
            stages["tokenize"] = time.perf_counter() - t
            t = time.perf_counter()
            inp = {k: v.to("cuda") for k, v in inp.items()}
            torch.cuda.synchronize()
            stages["input_h2d"] = time.perf_counter() - t
            t = time.perf_counter()
            with torch.amp.autocast("cuda"), torch.no_grad():
                vec = s.model.encode_query(inp)
                torch.cuda.synchronize()
                stages["encode_including_offload"] = time.perf_counter() - t
                t = time.perf_counter()
                mat = vec.cpu().detach().numpy()
            stages["embedding_d2h"] = time.perf_counter() - t
            t = time.perf_counter()
            scores, ix = s.retriever.search(mat, 5)
            stages["cpu_faiss"] = time.perf_counter() - t
            t = time.perf_counter()
            hits = [
                visible(
                    [
                        {
                            "docid": s.lookup[i],
                            "score": float(z),
                            "text": s.docid_to_text.get(s.lookup[i], "Text not found"),
                        }
                        for z, i in zip(zz, ii)
                    ]
                )
                for zz, ii in zip(scores, ix)
            ]
            stages["fetch_and_snippet"] = time.perf_counter() - t
            return hits, stages

        bt = {}
        for size in (2, 4):
            phase[0] = f"batch{size}"
            group = []
            for index in range(0, len(incoming), size):
                t = time.perf_counter()
                hits, stages = batch(incoming[index : index + size])
                elapsed = time.perf_counter() - t
                group.append(
                    {
                        "seconds": elapsed,
                        "stages": stages,
                        "versus_scalar": [
                            check(v, refs[index + j]) for j, v in enumerate(hits)
                        ],
                    }
                )
            bt[str(size)] = group
        # A separate instrumented scalar pass. CUDA memcpy durations can overlap; report explicit unions.
        phase[0] = "profile"
        profile = {}
        try:
            from torch.profiler import ProfilerActivity
            from torch.profiler import profile as profiler

            t = time.perf_counter()
            with profiler(
                activities=[ProfilerActivity.CPU, ProfilerActivity.CUDA]
            ) as prof:
                hits, stage_times = batch(incoming[:1])
            profile["profiled_wall"] = time.perf_counter() - t
            trace = WORK / "profile.json"
            prof.export_chrome_trace(str(trace))
            data = read(trace)
            cats = defaultdict(list)
            by = defaultdict(int)
            for e in data.get("traceEvents", []):
                if e.get("ph") != "X" or "dur" not in e:
                    continue
                cat = e.get("cat", "")
                name = e.get("name", "").lower()
                if cat == "gpu_memcpy":
                    key = (
                        "h2d"
                        if "htod" in name or "h2d" in name
                        else "d2h"
                        if "dtoh" in name or "d2h" in name
                        else "other_memcpy"
                    )
                    cats[key].append((e["ts"], e["ts"] + e["dur"]))
                    by[key] += int(e.get("args", {}).get("bytes", 0))
                elif cat == "kernel":
                    cats["kernels"].append((e["ts"], e["ts"] + e["dur"]))

            def union(spans):
                end = -float("inf")
                total = 0
                for lo, hi in sorted(spans):
                    total += max(0, hi - max(end, lo))
                    end = max(end, hi)
                return total / 1e6

            profile.update(
                stage_times=stage_times,
                versus_scalar=check(hits[0], refs[0]),
                categories={
                    k: {
                        "n": len(v),
                        "sum_seconds": sum(hi - lo for lo, hi in v) / 1e6,
                        "union_seconds": union(v),
                        "bytes": by.get(k),
                    }
                    for k, v in cats.items()
                },
            )
        except (RuntimeError, ValueError, OSError) as err:
            profile["profile_error"] = type(err).__name__
        phase[0] = "finished"
    finally:
        stop.set()
        sampler.join()
    metrics = {
        tag: {
            k: summaries([r[i] for r in rr])
            for i, k in enumerate(
                (
                    "gpu_percent",
                    "used_gpu_MiB",
                    "pcie_width",
                    "pcie_generation",
                    "system_cpu_percent",
                    "available_ram_GiB",
                )
            )
        }
        for tag, rr in samples.items()
    }
    out = {
        "local_only": True,
        "actor_api_requests": 0,
        "device": read(WORK / "loaded.json"),
        "load_including_query_selection_s": load,
        "warmup_s": warm_seconds,
        "warmup_matches_archive": check(warm, incoming[0][2]),
        "scalar": single,
        "batch": bt,
        "cuda_profiler": profile,
        "sampled_machine": metrics,
        "torch_peak_allocated_MiB": torch.cuda.max_memory_allocated() / 2**20,
        "torch_peak_reserved_MiB": torch.cuda.max_memory_reserved() / 2**20,
    }
    (OUT / "retriever_probe.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n",
        encoding="utf8",
        newline="\n",
    )
    print(
        "Measured four real queries; aggregate stored in reports/runtime_audit/retriever_probe.json"
    )


if __name__ == "__main__":
    run_probe()
