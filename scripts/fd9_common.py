"""FD9 paths, protocol seals and strictly separated data access."""

import json
import sqlite3
import sys

from common import ART, LOCAL, ROOT, read, sha
from experiment_runtime.scheduler import publish_bytes
from fd8_common import array, digest, filehash, lock, norm, time_lock, utc

BASE = "2aab5e56aad9312dd8f8a16158c991c02db4695a"
FD = LOCAL / "parallel_runs/fd9"
P, R, A = ROOT / "protocol/fd9", ROOT / "reports/fd9", ROOT / "assets/fd9"
MANUAL = ART / "experience/deepseek/finder.md"
ARMS = ("N", "K", "F", "L")
VENDOR = ROOT / "vendor/finder"
PUBLIC = (P, R, A)
__all__ = [
    "ARMS",
    "BASE",
    "FD",
    "LOCAL",
    "MANUAL",
    "ROOT",
    "VENDOR",
    "A",
    "P",
    "R",
    "array",
    "digest",
    "filehash",
    "gold",
    "ledger_rows",
    "lock",
    "manifest",
    "manual",
    "norm",
    "publish_bytes",
    "question",
    "read",
    "require_seal",
    "setup",
    "sha",
    "source_seal",
    "time_lock",
    "upstream",
    "utc",
    "verified_asset",
]


def setup():
    for p in [
        *PUBLIC,
        P / "prompts",
        *(
            FD / s
            for s in (
                "system",
                "custodian",
                "scoring",
                "cases",
                "runs",
                "ops",
                "receipts",
                "http",
                "protocol",
                "reviewer",
                "learning",
                "checkpoints",
                "tmp",
            )
        ),
    ]:
        p.mkdir(parents=True, exist_ok=True)


def upstream():
    path = str(VENDOR / "src")
    if path not in sys.path:
        sys.path.insert(0, path)


def manifest():
    return read(P / "sample_manifest.redacted.json")


def require_seal(phase):
    return read(FD / "system" / (phase + "-seal.json"))


def source_seal():
    return read(P / "source_seal.json")


def verified_asset():
    f = read(P / "asset_freeze.json")
    assert f["source_seal_sha256"] == filehash(P / "source_seal.json")
    for n, h in f["asset_files"].items():
        assert filehash(ROOT / n) == h
    assert f["learned_sha256"] == filehash(A / "L.md")
    return f


def question(case):
    if case.startswith("V"):
        verified_asset()
    data = read(FD / "cases" / (case + ".input.json"))
    assert sha(data["question"].encode()) == next(
        r["question_sha256"] for r in manifest()["cases"] if r["case"] == case
    )
    return data["question"]


def gold(case):
    if case.startswith("V"):
        verified_asset()
        require_seal("validation")
    else:
        require_seal("source-core" if int(case[1:]) <= 24 else "source-reserve")
    return read(FD / "scoring" / (case + ".gold.json"))["target"]


def manual(arm):
    if arm == "N":
        return None
    if arm == "K":
        assert filehash(A / "K.md") == read(P / "config.redacted.json")["K_sha256"]
        return (A / "K.md").read_text(encoding="utf8")
    verified_asset()
    if arm == "F":
        assert filehash(MANUAL) == read(P / "config.redacted.json")["F_sha256"]
        return MANUAL.read_text(encoding="utf8")
    if arm == "L":
        return (A / "L.md").read_text(encoding="utf8")
    raise ValueError("Unknown arm")


def ledger_rows():
    db = FD / "system/ledger.sqlite"
    if not db.is_file():
        return []
    with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as con:
        return [
            json.loads(v)
            for (v,) in con.execute("SELECT value FROM records ORDER BY rowid")
        ]
