"""ALF3-only custody, model lifecycle and study identity."""

import os
import msvcrt
import subprocess
from contextlib import contextmanager
from unittest.mock import patch

from alf0_common import (
    ROOT,
    IMAGE,
    digest,
    filehash,
    now,
    read,
    save,
    seed,
    sha,
    update,
)
from alf0_env import Worker as OfficialWorker
from alf0_actor import initial
from alf2r_common import events, lines, write_text, verify_files
from alf2r_common import system as archived_system
from alf2r_server import server
from analyze_alf0 import jsonl

BASE = "50ac2d847082ec1d397bf09b059e0f7733a6aff9"
GUIDE = "ALFWORLD_ALF3_TASK_GROUNDED_EXPERIENCE_TRANSFER_GUIDE.md"
P, R, A, W = (
    ROOT / (folder + "/alf3") for folder in ("protocol", "reports", "assets", ".local")
)
W0, W1, W2, WR = [ROOT / ".local" / n for n in ("alf0", "alf1", "alf2", "alf2_r")]
ARMS = ("O", "T", "S", "ST")
CASES = tuple(f"D{i:02}" for i in range(1, 25))


def sample_seed(namespace, case, decision=0):
    return seed(
        f"ALF3-v1|{namespace}|{case}" + (f"|d{decision:03}" if decision else "")
    )


def schedule():
    rows = []
    for rank in range(4):
        for k in range(6):
            c = CASES[4 * k + rank]
            rotation = (6 * rank + k) % 4
            for arm in ARMS[rotation:] + ARMS[:rotation]:
                rows.append(
                    dict(
                        run=c + "-" + arm,
                        case=c,
                        arm=arm,
                        kind=k + 1,
                        phase="formal",
                        repeat=1,
                    )
                )
    return rows


def system(arm):
    assert arm in ARMS
    return archived_system("T" if arm in ("T", "ST") else "O")


def initial_wire(reset, arm):
    wire = initial(reset)
    wire[0]["content"] = system(arm)
    return wire


class Worker(OfficialWorker):
    def __init__(self, label, source="new"):
        super().__init__(label)
        data = {"new": W, "prefix": W2, "smoke": W0}[source] / "selected"
        self.name = "alf3-" + label.lower() + "-" + str(os.getpid())
        self.args[self.args.index("--name") + 1] = self.name
        self.args[self.args.index("--mount") + 1] = (
            f"type=bind,source={data},target=/data,readonly"
        )

    def __enter__(self):
        dest = W / "worker_logs"
        dest.mkdir(parents=True, exist_ok=True)
        self.log = (dest / (self.name + ".log")).open("ab")
        self.proc = subprocess.Popen(
            self.args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log
        )
        return self


@contextmanager
def serving(label):
    model = read(P / "model.lock.json")
    # Only redirect legacy telemetry. The single-owner protocol pins every inference argument.
    with (
        patch("alf2r_server.W", W),
        server(label, model["layers"], model["context"]) as cfg,
    ):
        assert (
            cfg["offloaded"] == cfg["total_layers"] == 37
            and cfg["args"][3:] == model["argv"]
            and cfg["defaults"] == model["defaults"]
        )
        yield cfg


@contextmanager
def exclusive():
    folder = W / "system"
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "coordinator.lock").open("a+b") as f:
        if not f.tell():
            f.write(b"0")
            f.flush()
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
