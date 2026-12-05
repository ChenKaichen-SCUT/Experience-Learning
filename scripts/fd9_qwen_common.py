"""Private storage, historical proofs and dataset release barriers for local FD9."""

import json
import os
import subprocess
import sys
from contextlib import contextmanager

from experiment_runtime.scheduler import coordinator, publish_bytes
from fd9_common import (
    FD as HISTORY,
    P as ORIGINAL,
    LOCAL,
    ROOT,
    MANUAL,
    digest,
    filehash,
    read,
    sha,
    utc,
)

BASE = "7978d0cb28e6b543c4e4fa1bf50aac6d0f487772"
WORK = LOCAL / "parallel_runs/fd9_qwen"
CP = ROOT / "reports/fd9/checkpoints/source90"
P = ROOT / "protocol/fd9_qwen"
R = ROOT / "reports/fd9_qwen"
A = ROOT / "assets/fd9_qwen"
ARMS = ("N", "K", "F", "L-T")
PORT = 18082
ALIAS = "qwen3-8b-local"


def dump(path, data):
    publish_bytes(
        path, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()
    )
    return data


def setup():
    for name in (
        "system",
        "tmp",
        "http",
        "scoring",
        "learning",
        "checkpoints",
        "ops",
        "receipts",
        "runs",
        "cases",
        "offload",
        "hfcache",
        "frozen",
        "reviewer",
    ):
        (WORK / name).mkdir(parents=True, exist_ok=True)
    for p in (P, A, R):
        p.mkdir(exist_ok=True, parents=True)


def hermetic():
    for k in list(os.environ):
        if k.upper().endswith(("_PROXY", "_API_KEY", "_ACCESS_TOKEN")) or k.upper() in (
            "HF_TOKEN",
            "OPENAI_BASE_URL",
            "OPENAI_API_BASE",
            "LANGSMITH_API_KEY",
            "HTTP_PROXY",
            "HTTPS_PROXY",
            "ALL_PROXY",
        ):
            os.environ.pop(k, None)
    os.environ.update(
        NO_PROXY="127.0.0.1,localhost,::1",
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
        WANDB_MODE="disabled",
        DO_NOT_TRACK="1",
        OTEL_SDK_DISABLED="true",
        TOKENIZERS_PARALLELISM="false",
    )
    if getattr(hermetic, "installed", False):
        return
    import weakref

    own_listeners = weakref.WeakSet()

    def guard(event, args):
        if (
            event == "open"
            and isinstance(args[0], (str, bytes))
            and os.path.basename(os.fsdecode(args[0])).casefold() == "api.txt"
        ):
            raise PermissionError("FD9-Qwen never opens remote credentials")
        if (
            event == "socket.bind"
            and isinstance(args[1], tuple)
            and args[1][0] in ("127.0.0.1", "::1", "localhost", "")
            and args[1][1] == 0
        ):
            own_listeners.add(args[0])
        if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
            dest = args[0] if event == "socket.getaddrinfo" else args[-1]
            if isinstance(dest, tuple):
                if dest[1] not in (18081, 18082):
                    # Windows builds asyncio socket pairs on ephemeral loopback
                    # listeners owned by this very process.
                    ports = set()
                    for local in list(own_listeners):
                        try:
                            ports.add(local.getsockname()[1])
                        except OSError:
                            pass
                    if dest[1] not in ports:
                        raise PermissionError("Unregistered local service port")
                dest = dest[0]
            if dest not in ("127.0.0.1", "localhost", "::1", None):
                raise PermissionError("FD9-Qwen loopback-only research process")

    sys.addaudithook(guard)
    hermetic.installed = True


@contextmanager
def host():
    setup()
    hermetic()
    from parallel_experiment import activate_host

    with coordinator(WORK.parent, WORK.name) as rt:
        activate_host(WORK)
        from fd7_paths import initialize

        initialize()
        # Do this before other modules bind the historical functions.
        import fd7_control
        from experiment_runtime import payment

        def disabled(*args, **kwargs):
            raise PermissionError(
                "Remote inference and account access disabled for FD9-Qwen"
            )

        for name in ("call", "send_once", "account", "session"):
            setattr(fd7_control, name, disabled)
        payment.send_once = disabled
        yield rt


def historical():
    from fd9_checkpoint import verify
    from fd9_common import ledger_rows
    from fd9_learn import check_quotes

    verify()
    assert (
        subprocess.check_output(["git", "rev-parse", BASE], cwd=ROOT, text=True).strip()
        == BASE
    )
    sealed = read(ORIGINAL / "source_seal.json")
    seen = {
        r["id"]: r
        for r in (
            json.loads(x)
            for x in (CP / "calls.redacted.jsonl").read_bytes().splitlines()
        )
    }
    settled = ledger_rows()
    assert len(settled) == len(seen) == 1658
    wire = []
    for row in settled:
        i = row["id"]
        req = HISTORY / "http" / (i + ".request.json")
        rsp = HISTORY / "http" / (i + ".response.json")
        assert filehash(req) == seen[i]["request_sha256"] == row["request_sha256"]
        assert filehash(rsp) == seen[i]["response_sha256"] == row["response_sha256"]
        assert row["status"] == "ok"
        wire.append((i, row["request_sha256"], row["response_sha256"]))
    sources = []
    for phase, proof in sealed["trajectory_seals"].items():
        f = HISTORY / "system" / (phase + "-seal.json")
        assert filehash(f) == proof
        for i, d in read(f)["runs"].items():
            runfile = HISTORY / "runs" / (i + ".json")
            assert filehash(runfile) == d
            r = read(runfile)
            score = read(HISTORY / "scoring" / (i + ".verified.json"))
            assert score["trajectory_sha256"] == digest(r)
            assert digest(score) == next(
                v["scores"][i] for v in sealed["rows"] if i in v["scores"]
            )
            for op in r["ops"]:
                rec = read(HISTORY / "receipts" / (op["id"] + ".json"))
                assert (
                    op["receipt_sha256"] == digest(rec)
                    and sha(rec["text"].encode()) == op["visible_sha256"]
                )
            sources.append(
                {
                    "id": i,
                    "run_sha256": d,
                    "score_sha256": digest(score),
                    "operations": len(r["ops"]),
                }
            )
    assert read(HISTORY / "learning/pairs.json") == sealed["pairs"]
    reviews = []
    for pair in sealed["pairs"]:
        for kind in ("compare", "reflect"):
            i = kind + "-" + pair["id"]
            f = HISTORY / "learning" / (i + ".json")
            if i == "reflect-S21-r1":
                assert not f.exists() and i not in seen
                continue
            v = read(f)
            ans = read(HISTORY / "http" / (i + ".response.json"))["choices"][0][
                "message"
            ]["content"]
            assert json.loads(ans) == v["raw"] and v["pair"] == pair
            w = check_quotes(v["raw"].get("evidence", []), pair)
            assert w == v["verified_witnesses"] and (kind != "reflect" or v["admit"])
            reviews.append(
                {
                    "id": i,
                    "authorship": "historical_DeepSeek",
                    "pair": pair["id"],
                    "source_bytes_sha256": filehash(f),
                    "output_sha256": digest(v["raw"]),
                    "admitted": v["admit"],
                }
            )
    assert len(sources) == 90 and len(reviews) == 13
    conf = read(ORIGINAL / "config.redacted.json")
    assert (
        filehash(ROOT / "assets/fd9/K.md") == conf["K_sha256"]
        and filehash(MANUAL) == conf["F_sha256"]
    )
    assert not (ORIGINAL / "asset_freeze.json").exists()
    return dump(
        P / "source_import.lock.json",
        {
            "checkpoint": BASE,
            "checkpoint_manifest": filehash(CP / "manifest.json"),
            "source_seal": filehash(ORIGINAL / "source_seal.json"),
            "custodian_file": filehash(HISTORY / "custodian/selected.enc.json"),
            "untouched_manifest": filehash(ORIGINAL / "sample_manifest.redacted.json"),
            "sources": sources,
            "reviews": reviews,
            "historical_wire_digest": digest(wire),
            "historical_bills": len(wire),
            "historical_usd": 3.35603517,
            "historical_tokens": 90539998,
            "outstanding_remote": 0,
            "K_sha256": conf["K_sha256"],
            "F_sha256": conf["F_sha256"],
        },
    )


def slots():
    return [
        {"case": r["case"], "arm": a if a != "L" else "L-T"}
        for r in read(ORIGINAL / "sample_manifest.redacted.json")["cases"]
        if r["split"] == "validation"
        for a in r["order"]
    ]


def verified_freeze():
    f = read(P / "asset_freeze.json")
    assert (
        filehash(A / "L-T.md") == f["learned_sha256"]
        and filehash(P / "source_import.lock.json") == f["source_import_sha256"]
    )
    assert filehash(P / "plan.json") == f["plan_sha256"]
    return f


def release(answers=False):
    verified_freeze()
    if answers:
        proof = read(WORK / "system/first-answers-sealed.json")
        assert len(proof["runs"]) == 96 and all(
            filehash(WORK / "runs" / (i + ".json")) == h
            for i, h in proof["runs"].items()
        )
    from fd9_sample import decrypt

    source = HISTORY / "custodian/selected.enc.json"
    assert filehash(source) == read(P / "source_import.lock.json")["custodian_file"]
    data = read(source)
    for row in read(ORIGINAL / "sample_manifest.redacted.json")["cases"]:
        if row["split"] != "validation":
            continue
        alias = row["case"]
        if answers:
            dump(
                WORK / "scoring" / (alias + ".gold.json"),
                {"target": decrypt(data[alias]["answer"])},
            )
        else:
            q = decrypt(data[alias]["query"])
            assert sha(q.encode()) == row["question_sha256"]
            dump(WORK / "cases" / (alias + ".input.json"), {"question": q})


def hardware():
    import psutil
    import shutil

    def ps(cmd):
        v = subprocess.check_output(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                cmd + " | ConvertTo-Json -Compress",
            ],
            text=True,
        )
        return json.loads(v)

    def nvidia():
        cols = "name,driver_version,memory.total,memory.used,memory.free,pcie.link.gen.current,pcie.link.width.current,utilization.gpu,power.draw"
        line = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=" + cols, "--format=csv,noheader,nounits"],
            text=True,
        ).strip()
        return dict(zip(cols.split(","), [v.strip() for v in line.split(",")]))

    return {
        "utc": utc(),
        "ram": psutil.virtual_memory()._asdict(),
        "physical_installed_bytes": ps(
            "(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory"
        ),
        "processor": ps(
            "Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,NumberOfLogicalProcessors"
        ),
        "pagefile_mib": ps(
            "Get-CimInstance Win32_PageFileUsage | Select-Object AllocatedBaseSize,CurrentUsage,PeakUsage"
        ),
        "disk": {d: shutil.disk_usage(d + ":/")._asdict() for d in ("C", "D", "E")},
        "gpu": nvidia(),
        "retriever_listening": any(
            x.status == psutil.CONN_LISTEN and x.laddr.port == 18081
            for x in psutil.net_connections("tcp")
        ),
    }
