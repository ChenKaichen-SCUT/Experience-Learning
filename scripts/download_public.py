"""Fetch small, pinned public artifacts. For BCP only the footer and ID pages travel."""

import argparse
import concurrent.futures
import hashlib
import io
import os
import subprocess
import time
from datetime import datetime, timezone

import pyarrow.parquet as pq
import requests
from common import ART, ART_REV, BCP_REV, CODE, FINDER_REV, LOCAL, canonical, dump, sha

ART_REPO = "Yinxxx/finder-bcp-artifacts"
BCP_REPO = "Tevatron/browsecomp-plus"
UPSTREAM = "https://github.com/larryinx/finder.git"
PAPER = "https://arxiv.org/html/2611.35455v1"


def fetch(url, max_bytes, *, region=None):
    headers = {"Accept-Encoding": "identity"}
    if region is not None:
        start, end, size = region
        headers["Range"] = f"bytes={start}-{end - 1}"
    for attempt in range(3):
        try:
            with requests.get(url, headers=headers, stream=True, timeout=(8, 24)) as r:
                r.raise_for_status()
                if region is not None and (
                    r.status_code != 206
                    or r.headers.get("Content-Range")
                    != f"bytes {start}-{end - 1}/{size}"
                ):
                    raise ValueError("Server did not honor the exact byte range")
                if int(r.headers.get("Content-Length", 0)) > max_bytes:
                    raise ValueError("Response exceeds the file limit")
                data = bytearray()
                for piece in r.iter_content(32768):
                    data.extend(piece)
                    if len(data) > max_bytes:
                        raise ValueError("Response exceeds the file limit")
                if region is not None and len(data) != end - start:
                    raise ValueError("Incomplete range")
                return bytes(data)
        except (requests.RequestException, ValueError) as exc:
            if attempt == 2:
                # Avoid persisting signed redirect URLs.
                raise RuntimeError(
                    f"Download failed from {url.split('?')[0]} ({type(exc).__name__})"
                ) from None
            time.sleep(0.5 * (attempt + 1))


def git(*args):
    command = ["git", *args]
    # The vendored ACE/AppWorld bundles are unrelated to the FINDER source audit.
    env = {**os.environ, "GIT_LFS_SKIP_SMUDGE": "1"}
    result = subprocess.run(command, capture_output=True, env=env, check=False)
    if result.returncode and ("clone" in args or "fetch" in args):
        # Git on Windows can have an obsolete route while public HTTPS requests work.
        # Apply the OS route to this public upstream only, for one retry.
        proxy = requests.utils.get_environ_proxies(UPSTREAM).get("https")
        if proxy:
            index = int(env.get("GIT_CONFIG_COUNT", "0"))
            env.update(
                {
                    "GIT_CONFIG_COUNT": str(index + 1),
                    f"GIT_CONFIG_KEY_{index}": "http.https://github.com.proxy",
                    f"GIT_CONFIG_VALUE_{index}": proxy,
                }
            )
            result = subprocess.run(command, capture_output=True, env=env, check=False)
    if result.returncode:
        raise RuntimeError(
            f"Git could not complete the pinned public checkout (exit {result.returncode})"
        )
    return result.stdout


def checkout():
    if not (CODE / ".git").is_dir():
        CODE.parent.mkdir(parents=True, exist_ok=True)
        git(
            "clone",
            "--config",
            "core.longpaths=true",
            "--depth",
            "1",
            "--no-tags",
            "--no-checkout",
            UPSTREAM,
            str(CODE),
        )
    if git("-C", str(CODE), "remote", "get-url", "origin").decode().strip() != UPSTREAM:
        raise ValueError("Unexpected upstream origin")
    if git("-C", str(CODE), "rev-parse", "HEAD").decode().strip() != FINDER_REV:
        git("-C", str(CODE), "fetch", "--depth", "1", "origin", FINDER_REV)
    git("-C", str(CODE), "checkout", "--detach", FINDER_REV)
    if git("-C", str(CODE), "status", "--porcelain", "--untracked-files=no").strip():
        raise ValueError("Upstream worktree has local modifications")


class ProjectedFile(io.RawIOBase):
    """Virtual local Parquet: only metadata and selected column bytes are populated."""

    def __init__(self, size, pieces):
        super().__init__()
        self.size, self.pieces, self.pos = size, pieces, 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = (0, self.pos, self.size)[whence] + offset
        return self.pos

    def read(self, size=-1):
        end = self.size if size < 0 else min(self.pos + size, self.size)
        if end - self.pos > 2_000_000:
            raise ValueError("Unexpected large read")
        out = bytearray(end - self.pos)
        for start, piece in self.pieces:
            a, b = max(start, self.pos), min(start + len(piece), end)
            if a < b:
                out[a - self.pos : b - self.pos] = piece[a - start : b - start]
        self.pos = end
        return bytes(out)


def ids_from_shard(entry, base):
    size = entry["size"]
    src = f"{base}/datasets/{BCP_REPO}/resolve/{BCP_REV}/{entry['path']}"
    ranges = []

    def take(start, end):
        n = end - start
        if not (0 < n <= 2_000_000 and 0 <= start < end <= size):
            raise ValueError("Unexpected parquet layout")
        data = fetch(src + f"?fd0range={start}-{end - 1}", n, region=(start, end, size))
        ranges.append({"offset": start, "bytes": n, "sha256": sha(data)})
        return data

    tail = take(size - 8, size)
    if tail[-4:] != b"PAR1":
        raise ValueError("Invalid Parquet trailer")
    offset = size - 8 - int.from_bytes(tail[:4], "little")
    footer = take(offset, size - 8)
    meta = pq.read_metadata(io.BytesIO(b"PAR1" + footer + tail))
    pieces = [(0, b"PAR1"), (offset, footer + tail)]
    for i in range(meta.num_row_groups):
        group = meta.row_group(i)
        cols = [
            group.column(j)
            for j in range(group.num_columns)
            if group.column(j).path_in_schema == "query_id"
        ]
        if len(cols) != 1:
            raise ValueError("Missing or ambiguous query_id column")
        col = cols[0]
        start = (
            col.dictionary_page_offset
            if col.has_dictionary_page
            else col.data_page_offset
        )
        pieces.append((start, take(start, start + col.total_compressed_size)))
    projected = pq.ParquetFile(ProjectedFile(size, pieces)).read(columns=["query_id"])
    ids = projected.column("query_id").to_pylist()
    if any(not isinstance(x, str) or not x for x in ids):
        raise ValueError("Invalid query ID")
    return ids, {
        "path": entry["path"],
        "file_bytes": size,
        "upstream_lfs_sha256": entry["lfs"]["oid"],
        "ranges": ranges,
        "rows": len(ids),
        "ids_sha256": sha(canonical(ids)),
    }


def main():
    import json

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--hf-endpoint",
        default="https://huggingface.co",
        choices=["https://huggingface.co", "https://hf-mirror.com"],
    )
    p.add_argument("--part", default="all", choices=["all", "artifacts", "ids", "code"])
    a = p.parse_args()
    base = a.hf_endpoint
    LOCAL.mkdir(exist_ok=True)
    if a.part in ("all", "code"):
        checkout()
        (LOCAL / "paper.html").write_bytes(fetch(PAPER, 1_000_000))
        for figure in (
            "motivation_taxonomy.svg",
            "process_failure_changes.png",
            "process_outcome_changes.svg",
        ):
            # Figure filenames are verified against versioned arXiv HTML below.
            if figure.encode() in (LOCAL / "paper.html").read_bytes():
                (LOCAL / figure).write_bytes(
                    fetch(
                        PAPER.rsplit("/", 1)[0] + "/2611.35455v1/" + figure, 2_000_000
                    )
                )
    if a.part in ("all", "artifacts"):
        tree = json.loads(
            fetch(
                f"{base}/api/datasets/{ART_REPO}/tree/{ART_REV}?recursive=true", 400_000
            )
        )
        files = [
            f
            for f in tree
            if f["type"] == "file"
            and (
                f["path"] == "README.md"
                or f["path"].startswith(("taxonomy/", "experience/"))
            )
        ]

        def get_artifact(f):
            path = ART / f["path"]
            raw = path.read_bytes() if path.exists() else b""

            def matches(x):
                blob = b"blob " + str(len(x)).encode() + b"\0" + x
                return (
                    len(x) == f["size"] and hashlib.sha1(blob).hexdigest() == f["oid"]
                )

            if not matches(raw):
                raw = fetch(
                    f"{base}/datasets/{ART_REPO}/resolve/{ART_REV}/{f['path']}",
                    f["size"],
                )
                if not matches(raw):
                    raise ValueError(f"Git blob mismatch: {f['path']}")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(raw)
            return {
                "path": f["path"],
                "bytes": len(raw),
                "sha256": sha(raw),
                "git_blob": f["oid"],
            }

        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            records = list(
                pool.map(get_artifact, sorted(files, key=lambda f: f["path"]))
            )
        dump(LOCAL / "artifact_files.json", records)
        print(
            "Verified artifact files:",
            len(records),
            "bytes:",
            sum(f["bytes"] for f in records),
        )
    if a.part in ("all", "ids"):
        tree = json.loads(
            fetch(f"{base}/api/datasets/{BCP_REPO}/tree/{BCP_REV}/data", 100_000)
        )
        shards = sorted(
            (f for f in tree if f["path"].endswith(".parquet")), key=lambda f: f["path"]
        )
        ids, receipts = [], []
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            for values, receipt in pool.map(lambda f: ids_from_shard(f, base), shards):
                ids.extend(values)
                receipts.append(receipt)
        if len(ids) != 830 or len(set(ids)) != 830:
            raise ValueError("Cannot establish the 830 distinct IDs")
        dump(LOCAL / "official_ids.json", ids)
        dump(LOCAL / "id_receipts.json", receipts)
        print(
            "Verified unique IDs:",
            len(ids),
            "range bytes:",
            sum(d["bytes"] for r in receipts for d in r["ranges"]),
        )
    dump(
        LOCAL / f"download_{a.part}.json",
        {"completed_utc": datetime.now(timezone.utc).isoformat(), "hf_transport": base},
    )


if __name__ == "__main__":
    main()
