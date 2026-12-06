"""Isolated, loopback-only one-step engineering replays. Never advance a task."""

import argparse
import json
import os
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

import psutil
import requests

from fd9_qwen_common import (
    ALIAS,
    PORT,
    ROOT,
    WORK,
    dump,
    filehash,
    hermetic,
    read,
    sha,
    utc,
)
from fd9_qwen_model import encoded, server_request

AUDIT = ROOT / ".local/qwen_capability_audit"
PLAN = ROOT / "protocol/qwen_capability_audit/mode_probe.json"
CASES = ("V01", "V02", "V03")
ARMS = ("N", "K", "F", "L-T")


def source_ids():
    for case in CASES:
        for arm in ARMS:
            key = f"qwen-{case}-{arm}"
            for decision in read(WORK / "runs" / (key + ".json"))["decisions"]:
                yield decision["id"], "actor"
            yield key + "-judge", "answer_judge"
            yield key + "-ev", "evidence_judge"
        yield f"qwen-review-{case}-L-T-K", "pair_review"


def post(route, obj):
    response = server_request(route, encoded(obj))
    response.raise_for_status()
    return response.json()


def listeners():
    return [
        c
        for c in psutil.net_connections("tcp")
        if c.status == psutil.CONN_LISTEN and c.laddr.port == PORT
    ]


@contextmanager
def cold_slot(args, tag, lock):
    if listeners():
        raise RuntimeError("Pinned local port already in use")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("LLAMA_")
        and not any(w in k.upper() for w in ("KEY", "SECRET", "TOKEN", "PROXY"))
    }
    env.update(
        HF_HUB_OFFLINE="1", LLAMA_ARG_OFFLINE="1", NO_PROXY="127.0.0.1,localhost,::1"
    )
    start = time.monotonic()
    with (AUDIT / f"{tag}.server.log").open("ab") as log:
        proc = subprocess.Popen(
            args,
            env=env,
            cwd=Path(args[0]).parent,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            while True:
                if proc.poll() is not None or time.monotonic() - start > 150:
                    raise RuntimeError(
                        f"Local slot unavailable; inspect {tag}.server.log"
                    )
                try:
                    if server_request("/health").ok:
                        break
                except requests.RequestException:
                    pass
                time.sleep(0.4)
            bound = listeners()
            assert (
                len(bound) == 1
                and bound[0].pid == proc.pid
                and bound[0].laddr.ip == "127.0.0.1"
            )
            assert (
                sha(server_request("/props").json()["chat_template"].encode())
                == lock["template_sha256"]
            )
            assert [s["n_ctx"] for s in server_request("/slots").json()] == lock[
                "n_ctx_per_slot"
            ]
            assert ALIAS in {
                x["id"] for x in server_request("/v1/models").json()["data"]
            }
            yield round(time.monotonic() - start, 4)
        finally:
            proc.terminate()
            proc.wait(timeout=60)


def archived(ident, suffix):
    return WORK / "http" / (ident + "." + suffix + ".json")


def count_channels():
    target = AUDIT / "archived_channel_counts.json"
    if target.exists():
        rows = read(target)
        assert {r["id"] for r in rows} == {i for i, _ in source_ids()}
        assert all(
            r["response_sha256"] == filehash(archived(r["id"], "response"))
            for r in rows
        )
        return
    rows = []
    for ident, role in source_ids():
        path = archived(ident, "response")
        resp = read(path)
        msg = resp["choices"][0]["message"]

        def count(value):
            if not value:
                return 0
            return len(
                post(
                    "/tokenize",
                    {"content": value, "add_special": False, "parse_special": False},
                )["tokens"]
            )

        calls = msg.get("tool_calls") or []
        rows.append(
            dict(
                id=ident,
                role=role,
                response_sha256=filehash(path),
                completion=resp["usage"]["completion_tokens"],
                reasoning=count(msg.get("reasoning_content")),
                ordinary=count(msg.get("content")),
                function_names_and_arguments=sum(
                    count(c["function"][k])
                    for c in calls
                    for k in ("name", "arguments")
                ),
            )
        )
    dump(target, rows)


def execute(tokenizer_only=False):
    hermetic()
    AUDIT.mkdir(parents=True, exist_ok=True)
    plan = read(PLAN)
    lock = read(ROOT / "protocol/fd9_qwen/model.lock.json")
    actual = read(WORK / "system" / plan["server_receipt"])
    args = actual["command"]
    assert (
        actual["config"] == lock["config"]
        and actual["template_sha256"] == lock["template_sha256"]
    )
    assert args[args.index("--host") + 1] == "127.0.0.1" and "--offline" in args
    assert filehash(Path(args[0])) == lock["model"]["binaries"]["llama-server.exe"]
    assert (
        filehash(Path(args[args.index("-m") + 1]))
        == lock["model"]["artifacts"][0]["sha256"]
    )
    if tokenizer_only:
        with cold_slot(args, "tokenizer", lock):
            count_channels()
        return
    for ident, mode in plan["sequence"]:
        tag = ident + "-" + mode
        assert (ident, "actor") in list(source_ids()) and mode in ("off", "on")
        root = AUDIT / tag
        req = read(archived(ident, "request"))
        assert req["chat_template_kwargs"] == {"enable_thinking": True}
        assert (
            read(archived(ident, "response"))["usage"]["completion_tokens"]
            < plan["output_cap"]
        )
        req["chat_template_kwargs"] = {"enable_thinking": mode == "on"}
        req["max_tokens"] = min(plan["output_cap"], req["max_tokens"])
        raw = encoded(req)
        rec = root.with_suffix(".receipt.json")
        out = root.with_suffix(".response.json")
        marker = root.with_suffix(".dispatch.json")
        if rec.exists():
            saved = read(rec)
            assert saved["response_sha256"] == filehash(out) and saved[
                "request_sha256"
            ] == sha(raw)
            continue
        if marker.exists():
            raise RuntimeError(
                f"Resolve existing dispatch locally without resending: {tag}"
            )
        with cold_slot(args, tag, lock) as load_s:
            if not (AUDIT / "archived_channel_counts.json").exists():
                count_channels()
            template = post("/apply-template", req)["prompt"]
            meta = {
                "id": ident,
                "mode": mode,
                "source_request_sha256": filehash(archived(ident, "request")),
                "request_sha256": sha(raw),
                "template_sha256": sha(template.encode()),
                "prefilled_closed_think": template.rstrip().endswith("</think>"),
                "max_tokens": req["max_tokens"],
                "load_s": load_s,
                "start_utc": utc(),
            }
            # Exclusive creation makes an interrupted dispatch ineligible for an automatic retry.
            with marker.open("x", encoding="utf8") as f:
                json.dump(meta, f)
                f.flush()
                os.fsync(f.fileno())
            t = time.monotonic()
            resp = server_request("/v1/chat/completions", raw)
            wall = time.monotonic() - t
            with out.open("xb") as f:
                f.write(resp.content)
                f.flush()
                os.fsync(f.fileno())
            meta.update(
                wall_s=round(wall, 4),
                end_utc=utc(),
                http=resp.status_code,
                response_sha256=filehash(out),
            )
            dump(rec, meta)
            resp.raise_for_status()
            print(tag, "received", meta["wall_s"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tokenizer-only", action="store_true")
    execute(parser.parse_args().tokenizer_only)
