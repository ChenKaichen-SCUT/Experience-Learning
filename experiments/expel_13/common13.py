"""Paths and byte-preserving utilities for the independent three-arm experiment."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
E = [HERE.parent / f"expel_{i}" / "outputs" for i in range(13)]
sys.path[1:1] = [str(E[i].parent) for i in (12, 11, 10, 7, 6)]
from common7 import fh, get, put, th, sha, tag, pack, raw, gzrows, lines, locked, csvout, csvrows, envpaths
from common10 import stream, zipped, unz, jl, append, rel, git
from common12 import commands, feedback, plain

OUT = Path(os.environ.get("EXPEL13_OUT", HERE / "outputs")).resolve()
WORK = Path(os.environ.get("EXPEL13_WORK", ROOT / ".local/expel13")).resolve()
BASE = "4a8f45df6ba0c26645fef2b126e272719638db42"
TAGS = {"expel-7-action-effect-v1": "55c97fa57e674375f5d7d40b513af867ed719dfe",
        "expel-9-task-progress-v1": "9929df5e80cd8560e5cc79cdc4dee1ea0c30be55",
        "expel-12-action-proposal-v1": BASE}
ARMS = ("A", "B", "C")
BANK = E[12] / "action_experience_bank.jsonl.gz"
BANK_SHA = "9edb450ab776e1c77590de0668cb3961959bc6c0e57a2ed173bc6ff202823e98"
PARAM = E[7] / "models/UV_N/M2/parameters.npz"
PARAM_SHA = "e400e7ddfcf030e867dfa8f2bcf8d016f9e54e42e68605b176049bf398c80323"

def files(paths):
    return {rel(p): fh(p) for p in sorted(set(paths))}

def check_files(mapping):
    for name, digest in mapping.items():
        assert fh(ROOT / name) == digest, name

def runtime():
    sys.path.extend(envpaths())
    import shared4, world4
    WORK.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    shared4.WORK = world4.WORK = WORK
    shared4.OUT = OUT
    return shared4.configure()

def games():
    return get(OUT / "new_game_manifest.json")["games"]

def episode_path(t, arm):
    return OUT / "episodes" / arm / (t + ".json.gz")

def check_stage(name):
    record = get(OUT / (name + ".json"))
    check_files(record["files"])
    return record
