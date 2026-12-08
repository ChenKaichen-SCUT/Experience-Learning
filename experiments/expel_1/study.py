"""Locations and identities shared by the P1 experiment and its lightweight verifier."""

import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE_CODE = HERE.parent / "expel_0"
sys.path.insert(0, str(BASE_CODE))
from expel_paths import (
    filehash,
    game_task,
    jsonl,
    lines,
    packed,
    read,
    save,
    sha,
    write,
)  # noqa: F401 (shared serialization API)

BASE_OUT = BASE_CODE / "outputs"
REFERENCE = "214db5b7f7a2d014bb9da1df25ef45ef62d142d5"
RUN = Path(os.environ.get("EXPEL1_RUN_DIR", ROOT / ".local/expel1")).resolve()
OUT = RUN / "outputs" if "EXPEL1_RUN_DIR" in os.environ else HERE / "outputs"
DIAGNOSTIC = ("E2-P1", "E3-P1")
INDEPENDENT = ("E0", "E2-P0", "E2-P1", "E3-P0", "E3-P1")
PRIMARY_CONTRASTS = (
    ("E3-P1", "E3-P0"),
    ("E2-P1", "E2-P0"),
    ("E3-P1", "E0"),
    ("E2-P1", "E0"),
)


def prepare_transport():
    import model
    import environment

    RUN.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    model.WORK, model.OUT = RUN, OUT
    environment.WORK = RUN
    return model


def ensure_reference():
    import subprocess

    freeze = read(BASE_OUT / "evaluation_freeze.json")
    release = read(BASE_OUT / "release_manifest.json")
    for root, entries in (
        (BASE_CODE, freeze["source_files"]),
        (BASE_OUT, release["files"]),
    ):
        for name, digest in entries.items():
            assert filehash(root / name) == digest, name
    critical = [
        "learn.py",
        "upstream.py",
        "capacity.py",
        "model.py",
        "evaluate.py",
        "world_worker.py",
        "data.py",
        "retrieval.py",
    ]
    for name in critical:
        original = subprocess.check_output(
            ["git", "show", f"{REFERENCE}:experiments/expel_0/{name}"], cwd=ROOT
        )
        assert sha(original) == filehash(BASE_CODE / name), name
    published = subprocess.check_output(
        [
            "git",
            "show",
            f"{REFERENCE}:experiments/expel_0/outputs/release_manifest.json",
        ],
        cwd=ROOT,
    )
    assert sha(published) == filehash(BASE_OUT / "release_manifest.json")
