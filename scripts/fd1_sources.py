"""Acquire the two official encrypted run files and verify their LFS hashes."""

import hashlib
import os
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from common import LOCAL, ROOT, canonical, dump, read, sha
from common import REPORT as FD0_REPORT

BASE = "https://huggingface.co"
RUN_REPO = "Tevatron/browsecomp-plus-runs"
RUN_REV = "3c2b136c6382d2f7d43587bbc0a77f68b024c339"
MODELS = ("gpt5", "o3")
PRIVATE = LOCAL / "fd1"
RUNS = PRIVATE / "official_runs"
PUBLIC = ROOT / "reports" / "fd1"
PLAN = ROOT / "protocol" / "fd1"


def verified_splits():
    from normalize import make_split

    saved = LOCAL / "normalized" / "split_ids.json"
    splits = read(saved) if saved.exists() else make_split(read(LOCAL / "official_ids.json"))
    stored = read(FD0_REPORT / "inventory.json")["split_fingerprints"]
    if sum(map(len, splits.values())) != len(set().union(*map(set, splits.values()))):
        raise ValueError("Overlapping splits")
    if any(sha(canonical(sorted(v))) != stored[k]["sha256"] for k, v in splits.items()):
        raise ValueError("Split fingerprint mismatch")
    return splits


def scan_ids():
    splits = verified_splits()
    n = read(PLAN / "plan.json")["sampling"]["screen_n"]
    return sorted(splits["validation"], key=lambda q: (sha(("FD1-v1|val|" + q).encode()), q))[:n]


def digest_file(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def run_metadata():
    url = f"{BASE}/api/datasets/{RUN_REPO}/tree/{RUN_REV}/qwen3-embed-8b"
    res = requests.get(url, timeout=15)
    res.raise_for_status()
    info = {x["path"].split("/")[-1][:-6]: x for x in res.json() if x["path"].endswith(".jsonl")}
    return {
        m: {"path": info[m]["path"], "bytes": info[m]["size"], "sha256": info[m]["lfs"]["oid"]}
        for m in MODELS
    }


def download(model, info, deadline):
    RUNS.mkdir(exist_ok=True, parents=True)
    final = RUNS / (model + ".jsonl")
    expected = info["bytes"]
    if final.exists() and final.stat().st_size == expected and digest_file(final) == info["sha256"]:
        return
    partial = RUNS / (model + ".part")
    url = f"{BASE}/datasets/{RUN_REPO}/resolve/{RUN_REV}/{info['path']}"
    for attempt in range(3):
        if time.monotonic() >= deadline:
            break
        start = partial.stat().st_size if partial.exists() else 0
        if start == expected:
            break
        try:
            headers = {"Accept-Encoding": "identity"}
            if start:
                headers["Range"] = f"bytes={start}-"
            with requests.get(
                url,
                params={"download": "true", "fd1_offset": str(start)},
                headers=headers,
                stream=True,
                timeout=(10, 35),
            ) as res:
                res.raise_for_status()
                if (
                    start
                    and res.headers.get("Content-Range")
                    != f"bytes {start}-{expected - 1}/{expected}"
                ):
                    raise ValueError("Resume range was not honored")
                with partial.open("ab" if start else "wb") as f:
                    for chunk in res.iter_content(262144):
                        if time.monotonic() >= deadline or f.tell() + len(chunk) > expected:
                            raise ValueError("Download time or byte limit exceeded")
                        f.write(chunk)
        except (requests.RequestException, ValueError):
            continue
        break
    if (
        not partial.exists()
        or partial.stat().st_size != expected
        or digest_file(partial) != info["sha256"]
    ):
        raise ValueError("Incomplete or unverified public run: " + model)
    os.replace(partial, final)
    print(model, "verified", expected, flush=True)


def main():
    ids = scan_ids()
    PRIVATE.mkdir(parents=True, exist_ok=True)
    dump(PRIVATE / "scan_ids.json", ids)
    meta = run_metadata()
    dump(PRIVATE / "run_meta.json", meta)
    deadline = time.monotonic() + 12 * 60
    with ThreadPoolExecutor(2) as pool:
        results = [pool.submit(download, m, meta[m], deadline) for m in MODELS]
        for f in results:
            f.result()


if __name__ == "__main__":
    main()
