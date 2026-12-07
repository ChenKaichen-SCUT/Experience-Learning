"""Paths, identities and atomic records for the frozen ExpeL-0 run."""

import hashlib
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = ROOT / ".local/expel0"
OUT = HERE / "outputs"
DATA = ROOT / ".local/alf0/data/json_2.1.1"
MPNET = ROOT / ".local/models/all-mpnet-base-v2"
EXPEL = "e41ec9a24823e7b560c561ab191441b56d9bcefc"
BASE = "2c560ae5341a4cb84f9009960082388e27c89fe0"
EMBED_REV = "e8c3b32edf5434bc2275fc9bab85f82640a19130"
SEED = 42
CONTEXT = 40960
ARMS = {"E0": "no_learning", "E1": "retrieve_only", "E2": "insights_only", "E3": "full_expel"}
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(WORK / "deps"))


def read(path):
    return json.loads(Path(path).read_bytes())


def lines(path):
    with Path(path).open(encoding="utf8") as source:
        return [json.loads(line) for line in source if line.strip()]


def packed(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def filehash(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def write(path, content):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(content)
    os.replace(tmp, path)


def save(path, obj):
    write(path, (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode())


def jsonl(path, values):
    write(path, b"".join(packed(v) + b"\n" for v in values))


def game_task(reset):
    return reset["observation"].removeprefix("-= Welcome to TextWorld, ALFRED! =-\n\n").strip()
