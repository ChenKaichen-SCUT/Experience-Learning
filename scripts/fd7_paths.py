"""FD7 owns its state. Historical paths below are read-only sources."""

from common import LOCAL, ROOT, read, sha
from fd6_paths import (
    MANUAL,
    OLD,
    SOURCE,
    VENDOR,
    configure_env,
    digest,
    immutable,
    save,
    utc,
)

BASE = "3a2d311e118311deb076f0d84986830ec26018c5"
FD = LOCAL / "fd7"
PRIOR = LOCAL / "fd6"
P = ROOT / "protocol/fd7"
R = ROOT / "reports/fd7"
HIST = ("F04", "F05", "N02", "T07", "T02", "F03", "N01", "F02")
FAULT = ("F04", "F05", "N02")
ARMS = ("B", "D", "R")


__all__ = [
    "FD",
    "PRIOR",
    "P",
    "R",
    "BASE",
    "ROOT",
    "LOCAL",
    "MANUAL",
    "SOURCE",
    "VENDOR",
    "OLD",
    "read",
    "sha",
    "digest",
    "immutable",
    "save",
    "configure_env",
    "utc",
    "live",
    "initialize",
    "HIST",
    "FAULT",
    "ARMS",
]


def initialize():
    for name in (
        "cases",
        "scoring",
        "http",
        "receipts",
        "ops",
        "runs",
        "system",
        "offload",
        "hfcache",
        "tmp",
        "reviewer",
        "guards",
        "learning",
        "replays",
        "frozen",
    ):
        (FD / name).mkdir(parents=True, exist_ok=True)
    (P / "prompts").mkdir(parents=True, exist_ok=True)
    R.mkdir(parents=True, exist_ok=True)


def live():
    for name in ("closed", "identity_stop", "pause"):
        if (FD / "system" / (name + ".json")).is_file():
            raise RuntimeError("FD7 " + name)
