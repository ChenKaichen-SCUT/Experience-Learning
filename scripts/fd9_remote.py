"""Independently fetch the published main and check each release blob byte for byte."""

import argparse
import hashlib
import json
import subprocess
from uuid import uuid4

from fd9_release import ROOT, verify

REMOTE = "https://github.com/ChenKaichen-SCUT/Experience-Learning.git"


def verify_remote(expected):
    verify()
    if len(expected) != 40 or any(c not in "0123456789abcdef" for c in expected):
        raise ValueError("Expected full commit hash")
    tmp = ROOT / ".local/parallel_runs/fd9/tmp" / ("remote-" + uuid4().hex + ".git")
    tmp.mkdir(parents=True)

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(tmp), *args], stderr=subprocess.PIPE
        )

    git("init", "--bare")
    git("fetch", "--depth=1", REMOTE, "refs/heads/main:refs/heads/verified-main")
    head = git("rev-parse", "refs/heads/verified-main").decode().strip()
    if head != expected:
        raise ValueError(
            "Remote main differs from the expected release commit: " + head
        )

    def blob(name):
        return git("cat-file", "blob", head + ":" + name)

    name = "reports/fd9/manifest.json"
    published = blob(name)
    assert published == (ROOT / name).read_bytes()
    checks = {
        **json.loads(published)["files"],
        name: hashlib.sha256(published).hexdigest(),
    }
    for file, h in checks.items():
        b = blob(file)
        if hashlib.sha256(b).hexdigest() != h or b != (ROOT / file).read_bytes():
            raise ValueError("Remote byte mismatch in " + file)
    rec = {
        "commit": head,
        "remote": REMOTE,
        "ref": "refs/heads/main",
        "read_back_files_including_manifest": len(checks),
        "sha256": checks,
    }
    path = (
        ROOT / ".local/parallel_runs/fd9/system" / ("github-readback-" + head + ".json")
    )
    data = (json.dumps(rec, indent=2, sort_keys=True) + "\n").encode()
    if path.exists():
        assert path.read_bytes() == data
    else:
        path.write_bytes(data)
    print(head, len(checks), "remote files identical")
    return rec


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("expected_commit")
    verify_remote(parser.parse_args().expected_commit)
