"""Run the official local-only SSE server once the pinned inputs pass verification."""

import os
import subprocess
import time
from datetime import UTC, datetime

from common import ROOT, dump, read
from fd2_download import CUDA_WHEEL, DATA, FD, PREP_END, dest, selected, verified_path

VENDOR = ROOT / "vendor/finder"
PYTHON = FD / "env" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def process_env():
    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": os.pathsep.join(
                map(
                    str,
                    [
                        ROOT / "scripts",
                        FD / "extras",
                        FD / "tevatron/src",
                        VENDOR / "src",
                    ],
                )
            ),
            "PYTHONIOENCODING": "utf-8",
            "ATTN_IMPL": "sdpa",
            "FD2_CORPUS_DIR": str(DATA / "corpus/data"),
            "FD2_SNIPPET_TOKENIZER": str(DATA / "tokenizer"),
            "FD2_SERVICE_INFO": str(FD / "system/loaded.json"),
            "FD2_OFFLOAD_DIR": str(FD / "data/offload"),
            "HF_HOME": str(FD / "data/hfcache"),
            "HF_HUB_OFFLINE": "1",
            "HF_HUB_DISABLE_TELEMETRY": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "HF_HUB_DISABLE_PROGRESS_BARS": "1",
            "TOKENIZERS_PARALLELISM": "false",
            "LANGCHAIN_TRACING_V2": "false",
            "LANGSMITH_TRACING": "false",
            "WANDB_MODE": "disabled",
            "NO_PROXY": "127.0.0.1,localhost",
            "OMP_NUM_THREADS": "4",
            "MKL_NUM_THREADS": "4",
            "PIP_CACHE_DIR": str(FD / "pip-cache"),
            "TEMP": str(FD / "tmp"),
            "TMP": str(FD / "tmp"),
        }
    )
    for key in [
        "LANGSMITH_API_KEY",
        "LANGCHAIN_API_KEY",
        "WANDB_API_KEY",
        "HF_TOKEN",
        "OPENAI_API_KEY",
        "DEEPSEEK_API_KEY",
    ]:
        env.pop(key, None)
    return env


def wait_for(test):
    while not test():
        if (FD / "system/stop").exists() or time.time() >= PREP_END:
            raise TimeoutError("Setup closed")
        time.sleep(1)


def launch():
    if (FD / "system/stop").exists() or time.time() >= PREP_END:
        raise SystemExit("Original setup closed")
    env = process_env()
    (DATA / "offload").mkdir(exist_ok=True)
    wait_for(lambda: verified_path(CUDA_WHEEL).is_file())
    log = FD / "system" / "torch-install.log"
    with log.open("a", encoding="utf8") as out:
        subprocess.run(
            [
                str(PYTHON),
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-deps",
                str(dest(CUDA_WHEEL)),
            ],
            env=env,
            stdout=out,
            stderr=out,
            check=True,
            timeout=max(1, PREP_END - time.time())
            if PREP_END != float("inf")
            else None,
        )
    wait_for(lambda: all(verified_path(f).is_file() for f in selected()))
    cmd = [
        str(PYTHON),
        "-u",
        str(VENDOR / "third_party/BrowseComp-Plus/searcher/mcp_server.py"),
        "--searcher-type",
        "faiss",
        "--index-path",
        str(DATA / "index/qwen3-embedding-8b/corpus.shard*.pkl"),
        "--model-name",
        str(DATA / "model"),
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
        "18080",
    ]
    with (FD / "system/server.log").open("a", encoding="utf8") as out:
        proc = subprocess.Popen(cmd, cwd=VENDOR, env=env, stdout=out, stderr=out)
        dump(
            FD / "system/service_process.json",
            {
                "pid": proc.pid,
                "start_utc": datetime.now(UTC).isoformat(),
                "port": 18080,
            },
        )
        try:
            while proc.poll() is None:
                if time.time() >= PREP_END and not (FD / "system/ready.json").exists():
                    break
                if (FD / "system/stop").exists():
                    break
                if (FD / "system/ready.json").exists():
                    until = read(FD / "system/ready.json")["total_deadline_epoch"]
                    if until is not None and time.time() >= until:
                        break
                time.sleep(1)
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=20)
        print("Official server stopped", proc.returncode, flush=True)


if __name__ == "__main__":
    launch()
