"""One loopback-only llama.cpp slot and crash-safe local request accounting."""

import json
import os
import re
import socket
import sqlite3
import subprocess
import threading
import time
from contextlib import closing, contextmanager
from urllib.parse import urlsplit

import requests

from experiment_runtime.scheduler import publish_bytes
from fd9_qwen_common import ALIAS, PORT, ROOT, WORK, digest, dump, read, sha, utc

BASE_URL = f"http://127.0.0.1:{PORT}"
MODEL = ROOT / ".local/models/qwen3-8b/Qwen3-8B-Q4_K_M.gguf"
ACTIVE = threading.RLock()
ALLOWED = {
    "/health",
    "/v1/models",
    "/props",
    "/slots",
    "/tokenize",
    "/apply-template",
    "/v1/chat/completions/input_tokens",
    "/v1/chat/completions",
}


class LocalFault(Exception):
    pass


class Capacity(LocalFault):
    pass


class TransportInterrupted(RuntimeError):
    """Stop the coordinator with its last durable receipt available for resume."""


def recorded_error(data, ident):
    err = data.get("error") if isinstance(data, dict) else None
    if isinstance(err, dict):
        if err.get("type") == "exceed_context_size_error" or (
            isinstance(err.get("n_prompt_tokens"), int)
            and isinstance(err.get("n_ctx"), int)
            and err["n_prompt_tokens"] >= err["n_ctx"]
        ):
            return Capacity("Recorded local server context limit for " + ident)
    return LocalFault("Recorded local HTTP/identity error for " + ident)


def endpoint(path):
    if path not in ALLOWED or urlsplit(BASE_URL).netloc != f"127.0.0.1:{PORT}":
        raise PermissionError("Unregistered local inference route")
    return BASE_URL + path


def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def server_request(path, body=None):
    with requests.Session() as s:
        s.trust_env = False
        r = s.request(
            "GET" if body is None else "POST",
            endpoint(path),
            headers={"Content-Type": "application/json"},
            data=body,
            allow_redirects=False,
            timeout=(4, None),
        )
        if 300 <= r.status_code < 400:
            raise PermissionError("Local redirects disabled")
        return r


def base_messages(messages, tools=None, schema=None):
    req = {
        "model": ALIAS,
        "messages": messages,
        "stream": False,
        "temperature": 0.6,
        "top_p": 0.95,
        "top_k": 20,
        "min_p": 0,
        "chat_template_kwargs": {"enable_thinking": True},
    }
    if tools:
        req["tools"] = tools
    if schema:
        req["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "record", "schema": schema},
        }
    return req


def default_config(layers=0, context=32768, kv="f16"):
    return {
        "layers": layers,
        "context": context,
        "kv": kv,
        "slots": 1,
        "threads": 8,
        "batch": 512,
        "ubatch": 128,
        "flash": "on",
        "cpu_kv": False,
        "minimum_output_space": 2048,
    }


def seed(ident):
    return int(sha(("FD9-Qwen-v1|" + ident).encode())[:8], 16) % 2147483647


class Backend:
    def __init__(self, cfg, directory=WORK):
        self.config = dict(cfg)
        self.context = cfg["context"]
        self.root = directory
        self.dbpath = directory / "system/local.sqlite"
        self.dbpath.parent.mkdir(parents=True, exist_ok=True)
        (directory / "http").mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS calls (id TEXT PRIMARY KEY, request_hash TEXT NOT NULL, status TEXT NOT NULL, metadata TEXT NOT NULL, response BLOB)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS attempts(id TEXT NOT NULL, attempt INTEGER NOT NULL, started TEXT, ended TEXT, status TEXT, PRIMARY KEY(id,attempt))"
            )

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.dbpath, timeout=90)) as con, con:
            yield con

    def count(self, messages, tools=None, schema=None):
        try:
            resp = server_request(
                "/v1/chat/completions/input_tokens",
                encoded(base_messages(messages, tools, schema)),
            )
        except requests.RequestException as exc:
            raise TransportInterrupted(
                "Loopback tokenizer unavailable before dispatch"
            ) from exc
        if resp.status_code != 200:
            raise LocalFault(
                "Local template token counting: HTTP " + str(resp.status_code)
            )
        return int(resp.json()["input_tokens"])

    def tokens(self, text):
        r = server_request(
            "/tokenize",
            encoded({"content": text, "add_special": False, "parse_special": False}),
        )
        r.raise_for_status()
        return len(r.json()["tokens"])

    def generate(
        self,
        role,
        ident,
        messages,
        tools=None,
        schema=None,
        *,
        phase,
        probe_max=None,
        projection=None,
        probe_seed=None,
    ):
        if not re.fullmatch(r"qwen-[A-Za-z0-9_-]+", ident):
            raise ValueError("Invalid namespaced local request ID")
        if (probe_max is not None or probe_seed is not None) and phase != "preflight":
            raise ValueError(
                "Diagnostic output capacity is only available for engineering probes"
            )
        counted = self.count(messages, tools, schema)
        if self.context - counted - 1 < 1:
            raise Capacity("No physical output capacity")
        body = base_messages(messages, tools, schema)
        body["seed"] = seed(ident) if probe_seed is None else probe_seed
        body["max_tokens"] = min(probe_max or self.context, self.context - counted - 1)
        raw = encoded(body)
        h = sha(raw)
        queued = time.monotonic()
        with ACTIVE:
            with self.db() as db:
                row = db.execute(
                    "SELECT request_hash,status,metadata,response FROM calls WHERE id=?",
                    (ident,),
                ).fetchone()
                if row and row[0] != h:
                    raise ValueError(
                        "Different input for immutable local request " + ident
                    )
                reqfile = self.root / "http" / (ident + ".request.json")
                resfile = self.root / "http" / (ident + ".response.json")
                publish_bytes(reqfile, raw)
                if row and row[3] is not None:
                    publish_bytes(resfile, row[3])
                    if row[1] != "received":
                        try:
                            error_data = json.loads(row[3])
                        except ValueError:
                            error_data = {}
                        raise recorded_error(error_data, ident)
                    return json.loads(row[3])
                attempt = (
                    db.execute(
                        "SELECT count(*) FROM attempts WHERE id=?", (ident,)
                    ).fetchone()[0]
                    + 1
                )
                if attempt > 2:
                    meta = json.loads(row[2])
                    meta.update(status="unconfirmed_after_one_recovery", end_utc=utc())
                    db.execute(
                        "UPDATE calls SET status=?,metadata=? WHERE id=?",
                        (meta["status"], json.dumps(meta), ident),
                    )
                    db.execute(
                        "UPDATE attempts SET ended=COALESCE(ended,?),status='interrupted_before_durable_response' WHERE id=? AND ended IS NULL",
                        (meta["end_utc"], ident),
                    )
                    db.commit()
                    raise LocalFault(
                        "Unconfirmed local attempt exhausted the single recovery for "
                        + ident
                    )
                if attempt > 1:
                    db.execute(
                        "UPDATE attempts SET status='interrupted_before_durable_response' WHERE id=? AND ended IS NULL",
                        (ident,),
                    )
                meta = {
                    "id": ident,
                    "role": role,
                    "phase": phase,
                    "backend": "local_llama_cpp",
                    "remote_requests": 0,
                    "remote_api_cost": 0,
                    "model": ALIAS,
                    "seed": body["seed"],
                    "request_sha256": h,
                    "config_sha256": digest(self.config),
                    "raw_prefix_sha256": digest(messages),
                    "input_tokens_counted": counted,
                    "max_tokens": body["max_tokens"],
                    "start_utc": utc(),
                    "queue_s": time.monotonic() - queued,
                    "attempt": attempt,
                    "projection": projection,
                }
                meta["identity"] = getattr(self, "identity", {})
                db.execute(
                    "INSERT OR REPLACE INTO calls VALUES(?,?,?,?,NULL)",
                    (ident, h, "dispatched", json.dumps(meta)),
                )
                db.execute(
                    "INSERT INTO attempts VALUES(?,?,?,NULL,'dispatched')",
                    (ident, attempt, meta["start_utc"]),
                )
            tick = time.monotonic()
            try:
                resp = server_request("/v1/chat/completions", raw)
            except requests.RequestException as exc:
                with self.db() as db:
                    db.execute(
                        "UPDATE attempts SET ended=?,status='interrupted_before_durable_response' WHERE id=? AND attempt=?",
                        (utc(), ident, attempt),
                    )
                raise TransportInterrupted(
                    "Loopback transport interrupted before durable response: " + ident
                ) from exc
            payload = resp.content
            try:
                data = json.loads(payload)
            except ValueError:
                data = {}
            ok = (
                resp.status_code == 200
                and data.get("model") == ALIAS
                and len(data.get("choices", [])) == 1
            )
            ch = data["choices"][0] if ok else {}
            status = "received" if ok else "http_or_identity_error"
            meta.update(
                end_utc=utc(),
                seconds=time.monotonic() - tick,
                http_status=resp.status_code,
                status=status,
                response_sha256=sha(payload),
                usage=data.get("usage", {}),
                timings=data.get("timings", {}),
                finish=ch.get("finish_reason"),
                ordinary_chars=len(ch.get("message", {}).get("content") or ""),
                native_calls=len(ch.get("message", {}).get("tool_calls") or []),
            )
            with self.db() as db:
                db.execute(
                    "UPDATE calls SET status=?,metadata=?,response=? WHERE id=?",
                    (status, json.dumps(meta), payload, ident),
                )
                db.execute(
                    "UPDATE attempts SET ended=?,status=? WHERE id=? AND attempt=?",
                    (meta["end_utc"], status, ident, attempt),
                )
            publish_bytes(resfile, payload)
            if not ok:
                raise recorded_error(data, ident)
            return data


def records():
    path = WORK / "system/local.sqlite"
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return [
            json.loads(v)
            for (v,) in db.execute("SELECT metadata FROM calls ORDER BY rowid")
        ]


@contextmanager
def serve(cfg, label):
    import psutil

    binary = next((ROOT / ".local/tools/llama.cpp/b12977").rglob("llama-server.exe"))
    with socket.socket() as q:
        if not q.connect_ex(("127.0.0.1", PORT)):
            raise RuntimeError("Local model port already occupied")
    args = [
        str(binary),
        "-m",
        str(MODEL),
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
        "--parallel",
        str(cfg["slots"]),
        "--ctx-size",
        str(cfg["context"]),
        "--n-gpu-layers",
        str(cfg["layers"]),
        "--cache-type-k",
        cfg["kv"],
        "--cache-type-v",
        cfg["kv"],
        "--flash-attn",
        cfg["flash"],
        "--threads",
        str(cfg["threads"]),
        "--threads-batch",
        str(cfg["threads"]),
        "--batch-size",
        str(cfg["batch"]),
        "--ubatch-size",
        str(cfg["ubatch"]),
        "--no-context-shift",
        "--fit",
        "off",
        "--cache-ram",
        "0",
        "--temp",
        "0.6",
        "--top-p",
        "0.95",
        "--top-k",
        "20",
        "--min-p",
        "0",
    ]
    if cfg["cpu_kv"]:
        args.append("--no-kv-offload")
    if cfg["context"] > 32768:
        args += [
            "--rope-scaling",
            "yarn",
            "--rope-scale",
            str(cfg["context"] // 32768),
            "--yarn-orig-ctx",
            "32768",
        ]
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("LLAMA_")
        and not any(w in k.upper() for w in ("KEY", "SECRET", "TOKEN", "PROXY"))
    }
    env.update(
        HF_HUB_OFFLINE="1", LLAMA_ARG_OFFLINE="1", NO_PROXY="127.0.0.1,localhost,::1"
    )
    stamp = str(time.time_ns())
    base = WORK / "system" / (label + "-" + stamp)
    start = time.monotonic()
    log = base.with_suffix(".log")
    with log.open("wb") as f:
        proc = subprocess.Popen(
            args,
            env=env,
            cwd=binary.parent,
            stdout=f,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            while True:
                if proc.poll() is not None:
                    raise LocalFault(
                        "Local llama-server exited before readiness; " + log.name
                    )
                try:
                    r = server_request("/health")
                    if r.status_code == 200:
                        break
                except requests.RequestException:
                    pass
                time.sleep(0.35)
            listeners = [
                x
                for x in psutil.net_connections("tcp")
                if x.status == psutil.CONN_LISTEN and x.laddr.port == PORT
            ]
            assert (
                len(listeners) == 1
                and listeners[0].pid == proc.pid
                and listeners[0].laddr.ip == "127.0.0.1"
            )
            props = server_request("/props").json()
            models = server_request("/v1/models").json()
            slots = server_request("/slots").json()
            assert any(x["id"] == ALIAS for x in models["data"])
            assert len(slots) == cfg["slots"] and all(
                s["n_ctx"] == cfg["context"] // cfg["slots"] for s in slots
            )
            template = props["chat_template"]
            info = {
                "config": cfg,
                "command": args,
                "load_s": time.monotonic() - start,
                "template_sha256": sha(template.encode()),
                "actual_slot_context": [s["n_ctx"] for s in slots],
                "pid": proc.pid,
                "model_alias": ALIAS,
                "metadata": models,
                "log": log.name,
            }
            dump(base.with_suffix(".json"), info)
            b = Backend(cfg)
            install = read(WORK / "system/installation.json")
            b.identity = {
                "weights_sha256": install["artifacts"][0]["sha256"],
                "build": install["commit"],
                "template_sha256": info["template_sha256"],
                "slot_context": info["actual_slot_context"],
            }
            yield b, info
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait()
