"""Load the pinned FINDER evaluation functions directly, without training and telemetry imports."""

import importlib.util
from functools import lru_cache

from common import ROOT

VENDOR = ROOT / "vendor/finder"


@lru_cache
def evaluation(name):
    if name not in ("answer_extract", "judge"):
        raise ValueError("Unknown evaluation module")
    spec = importlib.util.spec_from_file_location(
        "fd2_official_" + name, VENDOR / "src/hiexp/evaluation" / (name + ".py")
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
