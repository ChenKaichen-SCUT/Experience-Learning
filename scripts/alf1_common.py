"""ALF1 scope, seed schedule and upstream worker. No actor has access to the catalog."""

import os
import subprocess
from collections import Counter
from contextlib import contextmanager
import msvcrt

from alf0_common import (
    ROOT,
    IMAGE as IMAGE,
    digest as digest,
    filehash,
    now,
    read,
    save,
    seed,
    sha as sha,
    update as update,
)
from alf0_env import Worker as OfficialWorker

W = ROOT / ".local/alf1"
OLD = ROOT / ".local/alf0"
P = ROOT / "protocol/alf1"
R = ROOT / "reports/alf1"
CASES = tuple(f"B{i:02}" for i in range(1, 31))
FAILS = {"budget_exhausted", "env_terminal_not_won", "agent_stop"}
MENU_TEXT = (
    "The environment currently lists the following admissible commands.\n"
    "You may choose one command, using the original ACTION format.\n"
    "This list does not tell you which action will achieve the goal."
)
GUIDE = "ALFWORLD_ALF1_BEHAVIORAL_DIVERGENCE_LEARNING_OPPORTUNITY_GUIDE.md"


def kind(case):
    return (int(case[1:]) - 1) // 5 + 1


def schedule():
    return [
        f"B{5 * k + j:02}-r{n}"
        for n in range(1, 5)
        for j in range(1, 6)
        for k in range(6)
    ]


def run_seed(namespace, decision=None):
    tail = "" if decision is None else f"|d{decision:03}"
    return seed("ALF1-v1|" + namespace + tail)


def slot(run):
    case, rep = run.split("-")
    return dict(
        run=run,
        case=case,
        kind=kind(case),
        repeat=int(rep[1:]),
        arm="Free",
        phase="reserve" if rep == "r4" else "core",
        namespace=case + "|" + rep,
    )


def visible(wire, obs, arm):
    if arm != "Menu":
        return wire
    last = dict(wire[-1])
    last["content"] += "\n\n" + MENU_TEXT + "\n" + "\n".join(obs["admissible"])
    return [*wire[:-1], last]


class Worker(OfficialWorker):
    def __init__(self, label, mode="selected"):
        super().__init__(label, catalog=(mode == "catalog"))
        index = self.args.index("--name") + 1
        self.name = "alf1-" + label.lower().replace("_", "-") + "-" + str(os.getpid())
        self.args[index] = self.name
        index = self.args.index("--mount") + 1
        data = {
            "catalog": OLD / "data",
            "smoke": OLD / "selected",
            "selected": W / "selected",
        }[mode]
        self.args[index] = f"type=bind,source={data},target=/data,readonly"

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
    W.mkdir(parents=True, exist_ok=True)
    with (W / "coordinator.lock").open("a+b") as lock:
        if lock.tell() == 0:
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def events(run):
    return [read(p) for p in sorted((W / "episodes" / run).glob("d*.event.json"))]


def totals(rows):
    c = Counter(r["status"] for r in rows)
    return dict(
        n=len(rows),
        wins=c["won"],
        failures=sum(c[k] for k in FAILS),
        unknown=c["technical_unknown"],
        not_started=sum(v for k, v in c.items() if k.startswith("not_started")),
    )


def classify(rows):
    t = totals(rows)
    if t["wins"] and t["failures"]:
        return "mixed"
    if t["unknown"] or t["not_started"] or not t["n"]:
        return "insufficient_known"
    return "all_win" if t["wins"] else "all_fail"


def aggregate_gate(rows, systematic_fault=False):
    from collections import defaultdict

    by = defaultdict(list)
    for r in rows:
        by[r["case"]].append(r)
    mixed = sorted(c for c, g in by.items() if classify(g) == "mixed")
    kinds = sorted({kind(c) for c in mixed})
    return dict(
        mixed=mixed,
        kinds=kinds,
        counts=totals(rows),
        decision="pause"
        if systematic_fault
        else "closed"
        if len(mixed) >= 6 and len(kinds) >= 2
        else "open",
    )


def seal(path, builds):
    """Create an immutable hash seal once. Subsequent visits verify the same receipts."""
    values = {name: filehash(p) for name, p in builds.items()}
    if path.exists():
        assert read(path)["files"] == values
    else:
        save(path, dict(utc=now(), files=values))
    return read(path)
