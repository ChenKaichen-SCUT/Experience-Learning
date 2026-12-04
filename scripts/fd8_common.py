"""Shared paths and the frozen tool catalog for FD8. Only public identifiers leave this study."""

import hashlib
import json
from functools import lru_cache
from pathlib import Path

from common import LOCAL, ROOT, read, sha
from experiment_runtime.scheduler import publish_bytes
from fd6_paths import MANUAL, digest, utc

__all__ = [
    "ARMS",
    "AUX",
    "BASE",
    "FD",
    "FILES",
    "LOCAL",
    "MANUAL",
    "READERS",
    "ROOT",
    "P",
    "R",
    "array",
    "digest",
    "filehash",
    "init",
    "lock",
    "norm",
    "read",
    "sha",
    "time_lock",
    "tool",
    "utc",
    "wire",
]

BASE = "9bbf19ef257aeae3743d6ccd3c426b8c0199e2b9"
FD = LOCAL / "parallel_runs/fd8"
P, R = ROOT / "protocol/fd8", ROOT / "reports/fd8"
ARMS = ("O", "H", "G-B", "G-D", "G-R")
READERS = ARMS[1:]
AUX = ("6-read", "6-inspect", "6-open")
FILES = {
    "G-B": ("7", "T07-B1", "read_document"),
    "G-D": ("7", "T07-D1", "inspect_seen_document"),
    "G-R": ("7", "T07-R1", "read_document"),
    "6-read": ("6", "B", "read_document"),
    "6-inspect": ("6", "B", "inspect_document"),
    "6-open": ("6", "C", "open_document"),
}


def init():
    for p in [
        P,
        R,
        *(
            FD / n
            for n in (
                "protocol",
                "system",
                "cases",
                "blind",
                "reviewer",
                "scoring",
                "http",
                "receipts",
                "ops",
                "runs",
                "offline",
                "tmp",
            )
        ),
    ]:
        p.mkdir(parents=True, exist_ok=True)


def filehash(p):
    with Path(p).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


@lru_cache
def tool(arm):
    stage, source, name = FILES[arm]
    manifest = read(ROOT / f"reports/fd{stage}/asset_manifest.json")[source]["files"]
    prefix = f"assets/fd{stage}/{source}/"
    for path, expected in manifest.items():
        if filehash(ROOT / path) != expected:
            raise ValueError("Frozen asset mismatch: " + path)
    code = (ROOT / (prefix + name + ".py")).read_text(encoding="utf8")
    schema = read(ROOT / (prefix + name + ".schema.json"))
    assert schema["name"] == name
    return code, schema, manifest


def array(path):
    return [json.loads(line) for line in path.read_bytes().splitlines() if line.strip()]


def lock(path, obj):
    if path.exists():
        if read(path) != obj:
            raise ValueError("Locked content changed: " + path.name)
    else:
        publish_bytes(
            path, (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf8")
        )
    return obj


def time_lock(path, data):
    if path.exists():
        assert {k: v for k, v in read(path).items() if k != "utc"} == data
        return read(path)
    return lock(path, {**data, "utc": utc()})


def wire(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def norm(text):
    return " ".join(text.casefold().split())
