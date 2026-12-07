"""Local Qwen transport with native context, greedy decoding and durable receipts."""

from contextlib import contextmanager
import os
import subprocess
import time

import requests

from expel_paths import CONTEXT, OUT, ROOT, SEED, WORK, filehash, packed, read, save, sha
from alf0_model import ALIAS, BINARY, WEIGHTS
from fd9_qwen_model import server_request


def post(path, data):
    response = server_request(path, packed(data))
    if not response.ok:
        raise RuntimeError(f"{path} HTTP {response.status_code}: {response.text}")
    return response.json()


@contextmanager
def serving():
    from alf0_model import attest, listeners

    attest()
    if listeners():
        raise RuntimeError("The local model port is in use")
    args = [str(BINARY), "-m", str(WEIGHTS), "--host", "127.0.0.1", "--port", "18082",
            "--alias", ALIAS, "--offline", "--jinja", "--reasoning-format", "deepseek",
            "--parallel", "1", "--ctx-size", str(CONTEXT), "--n-gpu-layers", "99",
            "--cache-type-k", "q4_0", "--cache-type-v", "q4_0", "--flash-attn", "on",
            "--threads", "8", "--threads-batch", "8", "--batch-size", "512", "--ubatch-size", "128",
            "--no-context-shift", "--fit", "off", "--cache-ram", "0", "--temp", "0",
            "--repeat-penalty", "1", "--top-k", "1", "--top-p", "1", "--min-p", "0",
            "--predict", "-1", "--verbosity", "2"]
    env = {k: v for k, v in os.environ.items() if not k.startswith("LLAMA_")}
    env.update(HF_HUB_OFFLINE="1", NO_PROXY="127.0.0.1", LLAMA_ARG_OFFLINE="1")
    WORK.mkdir(parents=True, exist_ok=True)
    with (WORK / f"server-{time.time_ns()}.log").open("wb") as log:
        process = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, env=env,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            while process.poll() is None:
                try:
                    if server_request("/health").ok:
                        break
                except requests.ConnectionError:
                    pass
                time.sleep(.2)
            if process.poll() is not None:
                raise RuntimeError(f"Model startup failed. See {log.name}")
            assert any(s.pid == process.pid for s in listeners())
            props = server_request("/props").json()
            assert [s["n_ctx"] for s in server_request("/slots").json()] == [CONTEXT]
            assert sha(props["chat_template"].encode()) == read(ROOT / "protocol/alf1/model.lock.json")["template_sha256"]
            info = dict(model=ALIAS, native_context=CONTEXT, server_context=CONTEXT,
                        args=["llama-server", "-m", WEIGHTS.name, *args[3:]],
                        gguf_revision=read(ROOT / "protocol/alf1/model.lock.json")["gguf_revision"],
                        weight_sha256=filehash(WEIGHTS), server_sha256=filehash(BINARY),
                        template_sha256=sha(props["chat_template"].encode()))
            save(OUT / "model_runtime.json", info)
            yield
        finally:
            process.terminate()
            process.wait()


def tokens(text):
    return len(post("/tokenize", {"content": text, "add_special": False})["tokens"])


def generate(folder, messages, actor=False, cold=False):
    request = dict(model=ALIAS, messages=messages, stream=False, temperature=0, top_k=1,
                   top_p=1, min_p=0, repeat_penalty=1, seed=SEED, cache_prompt=not cold,
                   max_tokens=-1, chat_template_kwargs={"enable_thinking": False})
    if actor:
        request["stop"] = ["\n", "\n\n"]
    request_hash = sha(packed(request))
    result_path = folder / "response.json"
    if result_path.exists():
        receipt = read(result_path)
        assert receipt["request_sha256"] == request_hash
        return receipt
    save(folder / "request.json", request)
    start = time.perf_counter()
    try:
        body = post("/v1/chat/completions", request)
        receipt = dict(request_sha256=request_hash, response=body, seconds=time.perf_counter()-start)
        if body["choices"][0]["finish_reason"] == "length":
            raise ValueError(f"Native context exhausted: {body['usage']}")
    except Exception as exc:
        record = dict(error=repr(exc), request_sha256=request_hash, seconds=time.perf_counter()-start,
                      native_context=CONTEXT, response=locals().get("body"))
        try:
            record["input_tokens"] = post("/v1/chat/completions/input_tokens", request)["input_tokens"]
        finally:
            save(folder / f"error-{time.time_ns()}.json", record)
        raise
    save(result_path, receipt)
    return receipt
