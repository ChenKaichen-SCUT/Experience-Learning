"""Use the attested ALF0 Docker image for the official unseen split."""

import subprocess
from expel_paths import HERE, OUT, ROOT, WORK, game_task, packed, read, save, sha
from alf0_env import Worker


class UnseenWorker(Worker):
    def __init__(self, label):
        super().__init__("expel0-"+label, catalog=True)
        i = self.args.index(next(a for a in self.args if "target=/worker.py" in a))
        self.args[i] = self.args[i].replace("/worker.py", "/alf0_worker.py")
        self.args[i+1:i+1] = ["--mount", f"type=bind,source={HERE/'world_worker.py'},target=/worker.py,readonly"]

    def __enter__(self):
        self.log = (WORK / f"{self.name}.log").open("ab")
        self.proc = subprocess.Popen(self.args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log)
        return self

    def reset(self, game):
        return self.call("reset", path=game["path"], game_sha256=game["game_sha256"])


def freeze_resets():
    manifest = read(OUT / "test_manifest.json")
    image = subprocess.check_output(["docker","image","inspect","--format","{{.Id}}","local/alf0-text:aaba687"],text=True).strip()
    assert image == read(ROOT/"protocol/alf1/environment.lock.json")["image_id"]
    resets = {}
    with UnseenWorker("manifest") as worker:
        for g in manifest["games"]:
            reset = worker.reset(g)
            assert reset["game_id"] == g["game_id"] and not reset["won"]
            resets[g["task_id"]] = {"observation":reset["observation"], "reset_sha256":sha(packed(reset)),
                                    "matches_official_task":game_task(reset)==g["official_task"]}
    save(OUT / "test_resets.json", resets)
