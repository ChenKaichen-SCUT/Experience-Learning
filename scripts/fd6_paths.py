"""Stage-local storage. Immutable request/operation receipts live outside version control."""

import os
from datetime import UTC, datetime

from common import ART, LOCAL, ROOT, canonical, read, sha
from fd5_http import save

FD = LOCAL / "fd6"
P = ROOT / "protocol/fd6"
R = ROOT / "reports/fd6"
BASE = "40b23489898e03b6df59c29984cdb2f028b59454"
OLD = LOCAL / "fd2"
VENDOR = ROOT / "vendor/finder"
MANUAL = ART / "experience/deepseek/finder.md"
SOURCE = VENDOR / "src/search_ttl/agent/search_agent.py"
LEARN = ("T07", "F04", "T03", "T02")
TRANSFER = ("F03", "F05", "F02")
HIST = {
    "T07": ("fd3", "O", 4),
    "F04": ("fd5", "B", 17),
    "T03": ("fd3", "O", 6),
    "T02": ("fd3", "O", 3),
    "F03": ("fd5", "A", 2),
    "F05": ("fd5", "B", 5),
    "F02": ("fd5", "C", 2),
}
REPLAY = {"F04", "F05"}


def utc():
    return datetime.now(UTC).isoformat()


def digest(value):
    return sha(canonical(value))


def immutable(path, value):
    if path.exists():
        if read(path) != value:
            raise RuntimeError("Inconsistent frozen record: " + path.name)
    else:
        save(path, value)
    return value


def initialize():
    for name in (
        "http",
        "calls",
        "ops",
        "runs",
        "cases",
        "scoring",
        "system",
        "assets",
        "diagnostics",
        "receipts",
        "offload",
        "hfcache",
        "tmp",
    ):
        (FD / name).mkdir(parents=True, exist_ok=True)
    P.mkdir(parents=True, exist_ok=True)
    R.mkdir(parents=True, exist_ok=True)


def live():
    if (FD / "system/closed.json").exists():
        raise RuntimeError("FD6 sealed")
    if (FD / "system/identity_stop.json").exists():
        raise RuntimeError("Provider identity changed")


def configure_env():
    os.environ.update(
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
        WANDB_MODE="disabled",
        TOKENIZERS_PARALLELISM="false",
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
    )
