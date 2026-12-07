"""Verify or reconstruct the exact private preflight fixture from its public synthetic edition."""

import argparse
import re
from alf3_common import P, ROOT, WR, filehash, read, sha
from experiment_runtime.scheduler import publish_bytes


def verify_private_fixture(restore=False):
    lock = read(P / "public_fixture.lock.json")
    path = ROOT / lock["published"]
    assert filehash(path) == lock["published_sha256"]
    reset = read(WR / "episodes/C24-T/reset.json")["observation"]
    goal = re.search(r"(?m)^Your task is to: put two ([a-z]+) in ([a-z]+)\.$", reset)
    assert goal is not None
    data = path.read_bytes()
    for generic, noun in (
        ("testwidget", goal[1]),
        ("testcrate", goal[2]),
        ("testspoon", "spoon"),
        ("testcabinet", "cabinet"),
        ("testapple", "apple"),
        ("testnote", "note"),
    ):
        data = data.replace(generic.encode(), noun.encode())
    assert sha(data) == lock["frozen_sha256"]
    original = ROOT / lock["original"]
    if original.exists():
        assert original.read_bytes() == data
    elif restore:
        publish_bytes(original, data)
    return lock["frozen_sha256"]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--restore", action="store_true")
    print(verify_private_fixture(p.parse_args().restore))
