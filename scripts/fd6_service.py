"""Run only the already-installed localhost deployment, until explicitly closed."""

import os
import subprocess
import time

from fd6_paths import FD, OLD, ROOT, VENDOR, configure_env, initialize, live, save, utc


def serve():
    initialize()
    live()
    configure_env()
    data = OLD / "data"
    env = {
        k: v
        for k, v in os.environ.items()
        if not any(s in k.upper() for s in ("TOKEN", "API_KEY", "PASSWORD", "SECRET"))
    }
    env.update(
        PYTHONPATH=os.pathsep.join(
            map(
                str,
                [
                    ROOT / "scripts",
                    OLD / "extras",
                    OLD / "tevatron/src",
                    VENDOR / "src",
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
        HF_HUB_DISABLE_TELEMETRY="1",
        HF_HUB_DISABLE_PROGRESS_BARS="1",
        TOKENIZERS_PARALLELISM="false",
        NO_PROXY="127.0.0.1,localhost",
        OMP_NUM_THREADS="4",
        MKL_NUM_THREADS="4",
        TEMP=str(FD / "tmp"),
        TMP=str(FD / "tmp"),
    )
    args = [
        OLD / "env/Scripts/python.exe",
        "-u",
        VENDOR / "third_party/BrowseComp-Plus/searcher/mcp_server.py",
        "--searcher-type",
        "faiss",
        "--index-path",
        data / "index/qwen3-embedding-8b/corpus.shard*.pkl",
        "--model-name",
        data / "model",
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
        proc = subprocess.Popen(
            list(map(str, args)), cwd=VENDOR, env=env, stdout=log, stderr=log
        )
        save(
            FD / "system/server.json",
            {"pid": proc.pid, "start_utc": utc(), "port": 18081},
        )
        try:
            while proc.poll() is None and not (FD / "system/stop").exists():
                time.sleep(0.5)
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait()
            save(
                FD / "system/service_end.json",
                {"end_utc": utc(), "exit": proc.returncode},
            )


if __name__ == "__main__":
    serve()
