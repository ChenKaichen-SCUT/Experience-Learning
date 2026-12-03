"""Shared paths, canonical fingerprints and stable report serialization."""

import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
ART = LOCAL / "public_artifacts"
CODE = LOCAL / "upstream" / "finder"
NORM = LOCAL / "normalized"
REPORT = ROOT / "reports" / "fd0"
PROTO = ROOT / "protocol" / "fd0"
MODELS = ("deepseek", "gptoss", "qwen36_35b")
METHODS = ("vanilla", "ace", "hiexp", "finder")
FAMILIES = ("SR", "EM", "EG", "PC", "CH", "IP")
FINDER_REV = "5ec44da85fc3a98463c8326cd0fd6e82a150b77f"
ART_REV = "a59109512ba3b4fae8673efed9dd8159c4c1ee77"
BCP_REV = "144cff8e35b5eaef7e526346aa60774a9deb941f"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding="utf-8", newline="\n")


def dump(path, value):
    write(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def jsonl(path, values):
    write(path, "".join(canonical(x).decode() + "\n" for x in values))


def table(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        out = csv.DictWriter(f, fields, lineterminator="\n")
        out.writeheader()
        out.writerows(rows)
