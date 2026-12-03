"""Reuse the offline FD2 model, corpus and flat index with a new bounded service."""

import os
import subprocess
import time

from common import ROOT, dump, read
from fd5_paths import FD, OLD, P, epoch, iso, now


def serve():
    plan = read(P / "plan.json")
    data = OLD / "data"
    vendor = ROOT / "vendor/finder"
    for name in ("offload", "tmp", "hfcache", "system"):
        (FD / name).mkdir(exist_ok=True, parents=True)
    env = os.environ.copy()
    for key in (
        "LANGSMITH_API_KEY",
        "LANGCHAIN_API_KEY",
        "WANDB_API_KEY",
        "HF_TOKEN",
        "OPENAI_API_KEY",
        "DEEPSEEK_API_KEY",
    ):
        env.pop(key, None)
    env.update(
        PYTHONPATH=os.pathsep.join(
            map(
                str,
                [
                    ROOT / "scripts",
                    OLD / "extras",
                    OLD / "tevatron/src",
                    vendor / "src",
                ],
            )
        ),
        PYTHONIOENCODING="utf-8",
        ATTN_IMPL="sdpa",
        FD2_CORPUS_DIR=str(data / "corpus/data"),
        FD2_SNIPPET_TOKENIZER=str(data / "tokenizer"),
        FD2_SERVICE_INFO=str(FD / "system/loaded.json"),
        FD2_OFFLOAD_DIR=str(FD / "offload"),
        HF_HOME=str(FD / "hfcache"),
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        HF_HUB_DISABLE_PROGRESS_BARS="1",
        TOKENIZERS_PARALLELISM="false",
        LANGCHAIN_TRACING_V2="false",
        LANGSMITH_TRACING="false",
        WANDB_MODE="disabled",
        NO_PROXY="127.0.0.1,localhost",
        OMP_NUM_THREADS="4",
        MKL_NUM_THREADS="4",
        TEMP=str(FD / "tmp"),
        TMP=str(FD / "tmp"),
    )
    setup = epoch(plan["setup_deadline_utc"])
    if now() >= setup or (FD / "system/stop").exists():
        raise RuntimeError("Setup window closed")
    args = [
        str(OLD / "env/Scripts/python.exe"),
        "-u",
        str(vendor / "third_party/BrowseComp-Plus/searcher/mcp_server.py"),
        "--searcher-type",
        "faiss",
        "--index-path",
        str(data / "index/qwen3-embedding-8b/corpus.shard*.pkl"),
        "--model-name",
        str(data / "model"),
        "--normalize",
        "--pooling",
        "eos",
        "--torch-dtype",
        "float16",
        "--k",
        "5",
        "--snippet-max-tokens",
        "512",
        "--transport",
        "sse",
        "--port",
        "18081",
    ]
    with (FD / "system/server.log").open("a", encoding="utf8") as log:
        proc = subprocess.Popen(args, cwd=vendor, env=env, stdout=log, stderr=log)
        dump(
            FD / "system/server.json",
            {"pid": proc.pid, "start_utc": iso(), "port": 18081},
        )
        try:
            while proc.poll() is None and not (FD / "system/stop").exists():
                if now() >= epoch(plan["experiment_cutoff_utc"]) or (
                    now() >= setup and not (FD / "system/ready.json").exists()
                ):
                    break
                time.sleep(0.5)
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=15)
            dump(
                FD / "system/service_end.json",
                {"end_utc": iso(), "exit": proc.returncode},
            )


if __name__ == "__main__":
    serve()
