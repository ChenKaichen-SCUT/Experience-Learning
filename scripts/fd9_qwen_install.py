"""Install pinned public artifacts. This module is never imported by an inference role."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
Q = ROOT / ".local/models/qwen3-8b"
TAG = "b12977"
BIN = ROOT / ".local/tools/llama.cpp" / TAG
SYS = ROOT / ".local/parallel_runs/fd9_qwen/system"
REV = "7c41481f57cb95916b40956ab2f0b139b296d974"
REPO = "Qwen/Qwen3-8B-GGUF"
WEIGHT = "Qwen3-8B-Q4_K_M.gguf"
HASH = "d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785"
COMMIT = "1579b02545274244eb159d204218d8dfab37baf0"
BLOCK = 16 * 1024**2


def session():
    s = requests.Session()
    s.trust_env = False
    if proxy := os.environ.get("FD9_DOWNLOAD_PROXY"):
        s.proxies = {"https": proxy}
    return s


def hashfile(path):
    with Path(path).open("rb") as f:
        h = hashlib.sha256()
        for chunk in iter(lambda: f.read(4 * 1024**2), b""):
            h.update(chunk)
        return h.hexdigest()


def specs():
    with session() as s:
        resp = s.get(
            f"https://huggingface.co/api/models/{REPO}/revision/{REV}?blobs=true",
            timeout=40,
        )
        resp.raise_for_status()
        m = resp.json()
        model = next(x for x in m["siblings"] if x["rfilename"] == WEIGHT)
        assert (
            m["sha"] == REV
            and model["lfs"]["sha256"] == HASH
            and model["size"] == 5027783488
        )
        prefix = f"https://huggingface.co/{REPO}/resolve/{REV}/"
        lic = next(x for x in m["siblings"] if x["rfilename"] == "LICENSE")
        data = s.get(prefix + "LICENSE", timeout=40)
        data.raise_for_status()
        assert (
            hashlib.sha1(
                f"blob {len(data.content)}\0".encode() + data.content
            ).hexdigest()
            == lic["blobId"]
        )
        (Q / "LICENSE").write_bytes(data.content)
        resp = s.get(
            f"https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/{TAG}",
            timeout=40,
        )
        files = [(Q / WEIGHT, prefix + WEIGHT, model["size"], HASH)]
        pinned = {
            f"llama-{TAG}-bin-win-cuda-12.4-x64.zip": (
                375547503,
                "0a95aeee1a1289fb88b982f40885d9a404a5d924d127c8f8b75e6242a24a9591",
            ),
            "cudart-llama-bin-win-cuda-12.4-x64.zip": (
                391443627,
                "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6",
            ),
        }
        if resp.status_code != 403 or "rate limit" not in resp.text.lower():
            resp.raise_for_status()
            repo = resp.json()
            assert repo["tag_name"] == TAG and repo["target_commitish"] == COMMIT
            for name, (size, digest) in pinned.items():
                a = next(x for x in repo["assets"] if x["name"] == name)
                assert a["size"] == size and a["digest"] == "sha256:" + digest
        for name, (size, digest) in pinned.items():
            files.append(
                (
                    BIN / name,
                    f"https://github.com/ggml-org/llama.cpp/releases/download/{TAG}/{name}",
                    size,
                    digest,
                )
            )
        return files


def segment(job):
    path, url, size, _, start, stop = job
    partial = path.with_suffix(path.suffix + ".partial")
    mark = path.parent / (path.name + ".ranges") / str(start)
    if mark.is_file():
        return
    for attempt in range(5):
        try:
            with (
                session() as s,
                s.get(
                    url
                    + f"?download=true&range_start={start}&try={attempt}&v={int(time.time())}",
                    headers={
                        "Range": f"bytes={start}-{stop - 1}",
                        "Accept-Encoding": "identity",
                    },
                    stream=True,
                    timeout=(15, 55),
                ) as r,
            ):
                r.raise_for_status()
                if (
                    r.status_code != 206
                    or r.headers.get("Content-Range")
                    != f"bytes {start}-{stop - 1}/{size}"
                ):
                    raise ValueError("Range response does not match pinned coordinates")
                n = 0
                with partial.open("r+b") as f:
                    f.seek(start)
                    for b in r.iter_content(262144):
                        if n + len(b) > stop - start:
                            raise ValueError("Oversized range")
                        f.write(b)
                        n += len(b)
                if n != stop - start:
                    raise OSError("Short range")
            mark.write_bytes(str(n).encode())
            return
        except (OSError, requests.RequestException, ValueError) as exc:
            if attempt == 4:
                raise RuntimeError(
                    f"Failed public artifact range {path.name} {start}: {type(exc).__name__}"
                ) from None
            time.sleep(1 + attempt)


def install():
    for d in (Q, BIN, SYS):
        d.mkdir(parents=True, exist_ok=True)
    files = specs()
    jobs = []
    for f, url, n, h in files:
        if f.exists():
            if hashfile(f) != h:
                raise ValueError("Existing file differs: " + f.name)
            continue
        p = f.with_suffix(f.suffix + ".partial")
        (f.parent / (f.name + ".ranges")).mkdir(exist_ok=True)
        if not p.exists():
            if shutil.disk_usage(f.parent).free < n + 1024**3:
                raise OSError("Insufficient free storage")
            with p.open("xb") as out:
                out.truncate(n)
        assert p.stat().st_size == n
        jobs.extend((f, url, n, h, a, min(a + BLOCK, n)) for a in range(0, n, BLOCK))
    jobs.sort(key=lambda x: x[4])
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(segment, jobs))
    lock = []
    for f, url, n, h in files:
        if not f.exists():
            p = f.with_suffix(f.suffix + ".partial")
            assert p.stat().st_size == n and hashfile(p) == h, f.name
            p.replace(f)
        lock.append({"name": f.name, "url": url, "bytes": n, "sha256": h})
        if f.suffix == ".zip":
            with zipfile.ZipFile(f) as archive:
                for x in archive.infolist():
                    dest = (BIN / x.filename).resolve()
                    if not dest.is_relative_to(BIN.resolve()):
                        raise ValueError("Invalid distribution member")
                    if not x.is_dir() and (
                        dest.suffix.lower() == ".dll"
                        or dest.name.lower()
                        in ("llama-server.exe", "license", "license.txt")
                    ):
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        with archive.open(x) as src, dest.open("wb") as out:
                            shutil.copyfileobj(src, out)
    exe = next(BIN.rglob("llama-server.exe"))
    version = subprocess.run(
        [str(exe), "--version"], capture_output=True, check=True
    ).stderr.decode(errors="replace")
    helptext = subprocess.run(
        [str(exe), "--help"], capture_output=True, check=True
    ).stdout
    (SYS / "llama-help.txt").write_bytes(helptext)
    metadata = {
        "repo": REPO,
        "revision": REV,
        "license": "Apache-2.0",
        "quantization": "Q4_K_M",
        "tag": TAG,
        "commit": COMMIT,
        "artifacts": lock,
        "binaries": {
            p.relative_to(BIN).as_posix(): hashfile(p)
            for p in BIN.rglob("*")
            if p.suffix.lower() in (".exe", ".dll")
        },
        "license_sha256": hashfile(Q / "LICENSE"),
        "version": version,
        "help_sha256": hashlib.sha256(helptext).hexdigest(),
    }
    (SYS / "installation.json").write_bytes(
        (json.dumps(metadata, indent=2) + "\n").encode()
    )
    print(REV, TAG, len(jobs), "ranges checked", exe.name)


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    install()
