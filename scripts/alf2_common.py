"""ALF2 study layout, fixed wire conditions and process isolation."""

import json
import msvcrt
import os
import subprocess
from contextlib import contextmanager
from alf0_actor import initial
from alf0_common import (
    ROOT,
    IMAGE as IMAGE,
    digest as digest,
    encode as encode,
    filehash as filehash,
    now as now,
    read as read,
    save as save,
    seed,
    sha as sha,
    update as update,
)
from alf0_env import Worker as UpstreamWorker
from experiment_runtime.scheduler import publish_bytes
from analyze_alf0 import jsonl as jsonl

W = ROOT / ".local/alf2"
W0 = ROOT / ".local/alf0"
W1 = ROOT / ".local/alf1"
P = ROOT / "protocol/alf2"
R = ROOT / "reports/alf2"
A = ROOT / "assets/alf2"
BASE = "da7b661f7add6b36d20c01a50493be5b42744992"
GUIDE = "ALFWORLD_ALF2_FEEDBACK_DRIVEN_RECOVERY_EXPERIENCE_LEARNING_GUIDE.md"
MIX = ("B01", "B03", "B04", "B05", "B06", "B08", "B22", "B27")
GUARDS = ("B02", "B07", "B26", "B28", "B29")
ARMS = ("O", "G", "L")
CASES = tuple(f"C{i:02}" for i in range(1, 25))
FAIL = {"budget_exhausted", "agent_stop", "env_terminal_not_won"}
SHELL = "Additional task guidance (apply only when its conditions hold):"


def lines(path):
    return [json.loads(x) for x in path.read_bytes().splitlines() if x]


def write_text(path, text):
    publish_bytes(path, text.encode("utf-8"))


def base_prompt():
    return (P / "prompts/actor.txt").read_text(encoding="utf8").strip()


def system(arm):
    assert arm in ARMS
    if arm == "O":
        return base_prompt()
    body = (A / (arm + ".md")).read_text(encoding="utf8").strip()
    return base_prompt() + "\n\n" + SHELL + ("\n" + body if body else "")


def initial_wire(ob, arm):
    wire = initial(ob)
    assert wire[0]["content"] == base_prompt()
    wire[0]["content"] = system(arm)
    return wire


def actual(ns, d=None):
    return seed("ALF2-v1|" + ns + (f"|d{d:03}" if d is not None else ""))


def queue():
    out = []
    for j in range(4):
        for k in range(6):
            case = CASES[4 * k + j]
            shift = (6 * j + k) % 3
            for arm in ARMS[shift:] + ARMS[:shift]:
                out.append(
                    dict(
                        run=case + "-" + arm,
                        case=case,
                        kind=k + 1,
                        arm=arm,
                        phase="eval",
                        repeat=1,
                        namespace="eval|" + case,
                    )
                )
    return out


def events(folder):
    return [read(f) for f in sorted(folder.glob("d*.event.json"))]


class Worker(UpstreamWorker):
    def __init__(self, label, smoke=False):
        super().__init__(label)
        i = self.args.index("--name") + 1
        self.name = "alf2-" + label.lower() + "-" + str(os.getpid())
        self.args[i] = self.name
        data = (W0 if smoke else W) / "selected"
        self.args[self.args.index("--mount") + 1] = (
            f"type=bind,source={data},target=/data,readonly"
        )

    def __enter__(self):
        folder = W / "worker_logs"
        folder.mkdir(parents=True, exist_ok=True)
        self.log = (folder / (self.name + ".log")).open("ab")
        self.proc = subprocess.Popen(
            self.args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log
        )
        return self


@contextmanager
def exclusive():
    folder = W / "system"
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "coordinator.lock").open("a+b") as f:
        if f.tell() == 0:
            f.write(b"0")
            f.flush()
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def verify_files(lock):
    for n, h in read(lock)["files"].items():
        assert filehash(ROOT / n) == h, n
