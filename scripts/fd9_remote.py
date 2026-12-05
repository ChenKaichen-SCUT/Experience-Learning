"""Independently fetch the published main and check each release blob byte for byte."""

import argparse
import hashlib
import json
import subprocess
from uuid import uuid4

from fd9_release import BASE, ROOT, verify

REMOTE = "https://github.com/ChenKaichen-SCUT/Experience-Learning.git"


def verify_remote(expected, checkpoint=False):
    if checkpoint:
        from fd9_checkpoint import CP
        from fd9_checkpoint import verify as verify_checkpoint

        verify_checkpoint()
        name = (CP / "manifest.json").relative_to(ROOT).as_posix()
    else:
        verify()
        name = "reports/fd9/manifest.json"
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

    published = blob(name)
    assert published == (ROOT / name).read_bytes()
    checks = {
        **json.loads(published)["files"],
        name: hashlib.sha256(published).hexdigest(),
    }
    # Also check mutable report entry points and analysis code outside the
    # immutable source checkpoint. Read their bytes from the fresh remote.
    updated = subprocess.check_output(
        ["git", "-C", str(ROOT), "diff", "--name-only", "-z", BASE, expected]
    )
    for item in updated.split(b"\0"):
        if item:
            file = item.decode("utf-8")
            checks.setdefault(
                file, hashlib.sha256((ROOT / file).read_bytes()).hexdigest()
            )
    for file, h in checks.items():
        b = blob(file)
        if hashlib.sha256(b).hexdigest() != h or b != (ROOT / file).read_bytes():
            raise ValueError("Remote byte mismatch in " + file)
    rec = {
        "commit": head,
        "scope": "source90_checkpoint" if checkpoint else "full_fd9",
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
    parser.add_argument(
        "--checkpoint", action="store_true", help="Verify the source-only publication."
    )
    args = parser.parse_args()
    verify_remote(args.expected_commit, checkpoint=args.checkpoint)
