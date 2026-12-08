"""Verify published receipts from a new remote-only sparse clone."""

import argparse
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from common2 import ROOT, WORK, save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--commit", default="HEAD", help="Revision already published to the repository"
    )
    parser.add_argument(
        "--proxy", help="Optional Git HTTPS proxy on the current workstation"
    )
    parser.add_argument("--parent", type=Path, default=WORK)
    args = parser.parse_args()
    remote = "https://github.com/ChenKaichen-SCUT/Experience-Learning.git"
    flags = ["git"]
    if args.proxy:
        flags.extend(["-c", "http.https://github.com.proxy=" + args.proxy])

    def git(*cmd, cwd=ROOT):
        return subprocess.check_output(
            [*flags, *cmd], cwd=cwd, text=True, encoding="utf8"
        ).strip()

    commit = git("rev-parse", "--verify", args.commit + "^{commit}")
    assert re.fullmatch("[a-f0-9]{40}", commit)
    parent = args.parent.resolve()
    parent.mkdir(parents=True, exist_ok=True)
    dest = Path(tempfile.mkdtemp(prefix=f"remote-verify-{commit[:10]}-", dir=parent))
    checkout = dest / "checkout"
    git(
        "clone",
        "--quiet",
        "--depth",
        "1",
        "--single-branch",
        "--branch",
        "main",
        "--filter=blob:none",
        "--no-checkout",
        remote,
        str(checkout),
    )
    if git("rev-parse", "HEAD", cwd=checkout) != commit:
        git("fetch", "--quiet", "--depth", "1", "origin", commit, cwd=checkout)
    git(
        "sparse-checkout",
        "set",
        "experiments/expel_0",
        "experiments/expel_1",
        "experiments/expel_2",
        "protocol/alf1",
        cwd=checkout,
    )
    git("checkout", "--quiet", "--detach", commit, cwd=checkout)
    assert git("rev-parse", "HEAD", cwd=checkout) == commit
    proc = subprocess.run(
        [sys.executable, "-E", "experiments/expel_2/run.py", "verify"],
        cwd=checkout,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    log = proc.stdout.decode("utf8", errors="replace")
    print(log, flush=True)
    proc.check_returncode()
    assert git("status", "--porcelain", cwd=checkout) == ""
    remote_main = git("ls-remote", remote, "refs/heads/main").split()[0]
    save(
        dest / "verification.json",
        dict(
            remote=remote,
            commit=commit,
            remote_main=remote_main,
            checkout=str(checkout),
            checked_utc=datetime.now(timezone.utc).isoformat(),
            git_status="clean",
            stdout=log,
        ),
    )
    print(f"Clean remote verification: {commit} (main {remote_main})", flush=True)
    print(dest / "verification.json", flush=True)


if __name__ == "__main__":
    main()
