"""ALF0 storage primitives; the run tree and records never share FINDER's ledger."""

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from experiment_runtime.scheduler import publish_bytes

ROOT = Path(__file__).resolve().parents[1]
W = ROOT / ".local/alf0"
P = ROOT / "protocol/alf0"
R = ROOT / "reports/alf0"
IMAGE = "local/alf0-text:aaba687"
COMMIT = "aaba6870f86c5be6a08a491f32a50b906227bc3e"
CASES = tuple(f"A{i:02d}" for i in range(1, 7))
QUEUE = [f"{c}-r{n}" for n in (1, 2) for c in CASES]


def now():
    return datetime.now(timezone.utc).isoformat()


def encode(value):
    return json.dumps(
        value, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(value):
    return sha(encode(value))


def filehash(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(path):
    return json.loads(Path(path).read_bytes())


def save(path, value):
    publish_bytes(
        path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
    )


def update(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".partial")
    tmp.write_bytes(encode(value))
    os.replace(tmp, path)


def seed(text):
    raw = int(sha(text.encode())[:8], 16)
    return {"raw": raw, "actual": raw % 2147483647}
