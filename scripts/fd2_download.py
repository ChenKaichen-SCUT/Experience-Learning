"""Pinned, resumable official retrieval artifacts. Verify every large artifact before use."""

import argparse
import hashlib
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import requests
from common import LOCAL, ROOT, dump, read

FD = LOCAL / "fd2"
DATA = FD / "data"
META = FD / "hfmeta.json"
REPOS = {
    "model": ("models", "Qwen/Qwen3-Embedding-8B"),
    "tokenizer": ("models", "Qwen/Qwen3-0.6B"),
    "corpus": ("datasets", "Tevatron/browsecomp-plus-corpus"),
    "index": ("datasets", "Tevatron/browsecomp-plus-indexes"),
}


# Research authorization window, from initial resource preflight.
def prep_end():
    amendment = ROOT / "protocol/fd2/timing_amendment.json"
    if amendment.exists() and read(amendment)["wall_clock_limit_active"] is False:
        return float("inf")
    return datetime.fromisoformat("2026-12-03T08:05:02+00:00").timestamp()


PREP_END = prep_end()
BLOCK = 32 * 1024**2
LOCK = threading.Lock()
STOP = threading.Event()


def choose(k, p):
    if k == "model":
        return p in (
            "config.json",
            "tokenizer.json",
            "tokenizer_config.json",
            "merges.txt",
            "vocab.json",
            "model.safetensors.index.json",
            "LICENSE",
        ) or p.endswith(".safetensors")
    if k == "tokenizer":
        return p in (
            "config.json",
            "tokenizer.json",
            "tokenizer_config.json",
            "merges.txt",
            "vocab.json",
            "LICENSE",
        )
    if k == "index":
        return p.startswith("qwen3-embedding-8b/") and p.endswith(".pkl")
    return p.startswith("data/") and p.endswith(".parquet")


def metadata():
    lock_path = ROOT / "protocol/fd2/sources.lock.json"
    pinned = read(lock_path)["retrieval_resources"] if lock_path.exists() else {}
    if META.is_file():
        meta = read(META)
        if pinned and any(
            (v["repo"], v["sha"]) != (pinned[k]["repo"], pinned[k]["sha"])
            for k, v in meta.items()
        ):
            raise ValueError("Cached source revision differs from the protocol")
        return meta

    def get(k):
        kind, name = REPOS[k]
        revision = ("/revision/" + pinned[k]["sha"]) if pinned else ""
        r = requests.get(
            f"https://huggingface.co/api/{kind}/{name}{revision}",
            params={"blobs": "true"},
            timeout=(5, 15),
        )
        r.raise_for_status()
        d = r.json()
        if pinned and d["sha"] != pinned[k]["sha"]:
            raise ValueError("Unexpected official revision")
        return k, {
            "repo": name,
            "kind": kind,
            "sha": d["sha"],
            "files": [f for f in d["siblings"] if choose(k, f["rfilename"])],
            "license": (d.get("cardData") or {}).get("license"),
        }

    with ThreadPoolExecutor(4) as ex:
        meta = dict(ex.map(get, REPOS))
    dump(META, meta)
    return meta


def selected():
    for k, r in metadata().items():
        for f in r["files"]:
            p = f["rfilename"]
            if not choose(k, p):
                continue
            url = (
                "https://huggingface.co/"
                + ("datasets/" if r["kind"] == "datasets" else "")
                + f"{r['repo']}/resolve/{r['sha']}/{p}"
            )
            yield {
                "group": k,
                "relative": p,
                "url": url,
                "bytes": f["size"],
                "sha256": (f.get("lfs") or {}).get("sha256"),
                "git_blob": f.get("blobId") or f.get("oid"),
            }


def dest(f):
    return DATA / f["group"] / f["relative"]


def verified_path(f):
    return dest(f).with_suffix(dest(f).suffix + ".verified.json")


def verify(f):
    h = hashlib.sha256()
    g = hashlib.sha1(f"blob {f['bytes']}\0".encode())
    file = dest(f)
    with file.open("rb") as inp:
        for chunk in iter(lambda: inp.read(2**20), b""):
            h.update(chunk)
            g.update(chunk)
    if file.stat().st_size != f["bytes"] or (
        h.hexdigest() != f["sha256"] if f["sha256"] else g.hexdigest() != f["git_blob"]
    ):
        raise ValueError("Published digest mismatch: " + f["relative"])
    dump(
        verified_path(f),
        {
            "sha256": h.hexdigest(),
            "bytes": file.stat().st_size,
            "verified_utc": datetime.now(timezone.utc).isoformat(),
        },
    )


def progress(f, a, b, part):
    expected = b - a
    path = dest(f)
    path.parent.mkdir(parents=True, exist_ok=True)
    if part.exists() and part.stat().st_size == expected:
        return
    for attempt in range(3):
        if STOP.is_set() or time.time() >= PREP_END:
            raise TimeoutError("Preparation deadline")
        offset = part.stat().st_size if part.exists() else 0
        if offset > expected:
            raise ValueError("Oversized partial file")
        first = a + offset
        try:
            ranged = expected != f["bytes"] or offset > 0
            headers = {"Accept-Encoding": "identity"}
            if ranged:
                headers["Range"] = f"bytes={first}-{b - 1}"
            url = f["url"]
            direct = False
            if (
                f["group"] == "model"
                and f["relative"].endswith(".safetensors")
                and attempt < 2
            ):
                url = (
                    "https://modelscope.cn/models/Qwen/Qwen3-Embedding-8B/resolve/fcd9221ff0c460fdd81bfd04f4bc5b014e58da5b/"
                    + f["relative"]
                )
                direct = True
            if f["group"] == "runtime":
                # Transport mirrors only. The PyTorch wheel's pinned SHA256 is mandatory before pip.
                if attempt < 2:
                    host = (
                        "https://mirror.sjtu.edu.cn/pytorch-wheels/",
                        "https://mirrors.aliyun.com/pytorch-wheels/",
                    )[attempt]
                    url = host + url.split("/whl/", 1)[1]
                else:
                    url = url.replace("download-r2.pytorch.org", "download.pytorch.org")
            session = requests.Session()
            session.trust_env = not direct
            with (
                session,
                session.get(
                    url,
                    params={"fd2r": f"{first}-{b - 1}-{time.time_ns()}"},
                    headers=headers,
                    stream=True,
                    timeout=(9, 30),
                ) as res,
            ):
                res.raise_for_status()
                if ranged and (
                    res.status_code != 206
                    or res.headers.get("Content-Range")
                    != f"bytes {first}-{b - 1}/{f['bytes']}"
                ):
                    raise ValueError("Official storage did not honor byte range")
                with part.open("ab") as out:
                    for buf in res.iter_content(262144):
                        if STOP.is_set() or time.time() >= PREP_END:
                            raise TimeoutError("Preparation deadline")
                        if out.tell() + len(buf) > expected:
                            raise ValueError("Oversized range")
                        out.write(buf)
            if part.stat().st_size == expected:
                return
        except (requests.RequestException, OSError, ValueError) as e:
            if attempt == 2:
                raise RuntimeError(
                    f"{f['group']} {f['relative']} range {a}: {type(e).__name__}"
                ) from None
    raise ValueError("Partial range")


WHEEL = "torch-2.9.1+cu128-cp313-cp313-win_amd64.whl"
CUDA_WHEEL = {
    "group": "runtime",
    "relative": WHEEL,
    "bytes": 2862036321,
    "url": "https://download-r2.pytorch.org/whl/cu128/" + WHEEL.replace("+", "%2B"),
    "sha256": "ad9183864acdd99fc5143d7ca9d3d2e7ddfc9a9600ff43217825d4e5e9855ccc",
    "git_blob": None,
}


def run(workers, wheel=False):
    if (FD / "system/stop").exists() or time.time() >= PREP_END:
        raise SystemExit("Original FD2 transfers closed")
    files = [CUDA_WHEEL] if wheel else list(selected())
    tasks = []
    remaining = {}
    for f in files:
        path = dest(f)
        if path.exists():
            verify(f)
            continue
        spans = []
        for off in range(0, f["bytes"], BLOCK):
            end = min(off + BLOCK, f["bytes"])
            p = path.with_name(path.name + f".range{off:012}")
            spans.append((f, off, end, p))
        remaining[str(path)] = len(spans)
        tasks.extend(spans)
    # Interleave components so early throughput measures cover the real dataset.
    tasks.sort(key=lambda t: (t[1], t[0]["bytes"]))
    issues = []
    with ThreadPoolExecutor(workers) as ex:
        futures = {ex.submit(progress, *t): t for t in tasks}
        for fut in as_completed(futures):
            f, a, b, part = futures[fut]
            path = dest(f)
            try:
                fut.result()
            except Exception as e:
                issues.append(str(e))
                if time.time() >= PREP_END:
                    STOP.set()
                continue
            remaining[str(path)] -= 1
            if remaining[str(path)] != 0:
                continue
            partial = path.with_suffix(path.suffix + ".assemble")
            with partial.open("wb") as out:
                for off in range(0, f["bytes"], BLOCK):
                    ch = path.with_name(path.name + f".range{off:012}")
                    with ch.open("rb") as inp:
                        for buf in iter(lambda: inp.read(2**20), b""):
                            out.write(buf)
            os.replace(partial, path)
            verify(f)
            # Only remove generated verified range copies of this exact file.
            for off in range(0, f["bytes"], BLOCK):
                path.with_name(path.name + f".range{off:012}").unlink()
            print(f["group"], path.name, "verified", f["bytes"], flush=True)
    dump(
        FD / ("runtime_download_status.json" if wheel else "download_status.json"),
        {
            "issues": issues[:16],
            "failed_ranges": len(issues),
            "finished_utc": datetime.now(timezone.utc).isoformat(),
        },
    )
    if issues:
        raise SystemExit("One or more ranges incomplete; partial bytes retained.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workers", type=int, default=12)
    p.add_argument("--cuda-wheel", action="store_true")
    opt = p.parse_args()
    run(opt.workers, opt.cuda_wheel)
