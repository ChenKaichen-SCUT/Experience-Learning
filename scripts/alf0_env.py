"""Run the official text worker in an isolated, no-network Docker container."""

import json
import os
import shutil
import subprocess
from pathlib import Path

from alf0_common import CASES, IMAGE, P, QUEUE, ROOT, W, filehash, read, save, seed


class Worker:
    def __init__(self, label, catalog=False):
        self.label = label
        data = W / ("data" if catalog else "selected")
        self.name = "alf0-" + label.lower().replace("_", "-") + "-" + str(os.getpid())
        self.args = [
            "docker",
            "run",
            "--rm",
            "-i",
            "--name",
            self.name,
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--tmpfs",
            "/tmp:rw,exec,nosuid,nodev,size=384m",
            "-e",
            "ALFWORLD_DATA=/data",
            "-e",
            "HOME=/tmp",
            "-e",
            "PYTHONHASHSEED=0",
            "-e",
            "OPENBLAS_NUM_THREADS=1",
            "-e",
            "OMP_NUM_THREADS=1",
            "--mount",
            f"type=bind,source={data},target=/data,readonly",
            "--mount",
            f"type=bind,source={ROOT / 'scripts/alf0_worker.py'},target=/worker.py,readonly",
            IMAGE,
            "python",
            "-u",
            "/worker.py",
        ]

    def __enter__(self):
        (W / "worker_logs").mkdir(parents=True, exist_ok=True)
        self.log = (W / "worker_logs" / (self.name + ".log")).open("ab")
        self.proc = subprocess.Popen(
            self.args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log
        )
        return self

    def call(self, op, **kw):
        self.proc.stdin.write((json.dumps({"op": op, **kw}) + "\n").encode())
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("Worker disconnected: " + self.name)
        r = json.loads(line)
        if not r["ok"]:
            raise RuntimeError(r["error"])
        return r["value"]

    def __exit__(self, *exc):
        try:
            if self.proc.poll() is None:
                self.call("close")
        finally:
            self.proc.stdin.close()
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                subprocess.run(
                    ["docker", "stop", "-t", "2", self.name], capture_output=True
                )
                self.proc.wait(timeout=20)
            self.proc.stdout.close()
            self.log.close()


def select():
    cat = W / "install/catalog.json"
    if not cat.exists():
        with Worker("catalog", catalog=True) as worker:
            save(cat, worker.call("catalog"))
    x = read(cat)
    selected = {}
    counts = {}
    duplicates = {}
    for t, case in enumerate(CASES, 1):
        by_type = [r for r in x["eligible"] if r["kind"] == t]
        counts[case] = len(by_type)
        unique = []
        seen = set()
        for r in by_type:
            sig = (r["game_sha256"], r["metadata_sha256"])
            if sig not in seen:
                unique.append(r)
                seen.add(sig)
        duplicates[case] = len(by_type) - len(unique)
        selected[case] = unique[0]
        if t == 1:
            selected["smoke"] = unique[1]
    assert len({r["path"] for r in selected.values()}) == 7
    dest = W / "selected"
    for r in selected.values():
        for filename in ("game.tw-pddl", "initial_state.pddl", "traj_data.json"):
            local = Path("json_2.1.1/train") / Path(r["path"]).parent / filename
            (dest / local).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(W / "data" / local, dest / local)
    shutil.copytree(W / "data/logic", dest / "logic", dirs_exist_ok=True)
    save(dest / "selected.json", selected)
    sample = {
        k: {
            j: r[j]
            for j in ("kind", "key", "game_sha256", "metadata_sha256", "initial_sha256")
        }
        for k, r in selected.items()
    }
    save(
        P / "sample_manifest.json",
        dict(
            split="train",
            path_definition="POSIX path to game.tw-pddl relative to train",
            selection="ascending sha256(ALF0-v1|train| + path), then path; deduplicate identical game and metadata by family",
            eligible=len(x["eligible"]),
            raw_metadata=x["raw"],
            excluded=x["excluded"],
            counts=counts,
            duplicates=duplicates,
            catalog_sha256=filehash(cat),
            games=sample,
            queue=QUEUE,
            run_seeds={q: seed("ALF0-v1|" + q.replace("-", "|")) for q in QUEUE},
            world_seed=1729,
        ),
    )


if __name__ == "__main__":
    select()
