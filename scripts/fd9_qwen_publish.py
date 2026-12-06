"""Publish the complete, verified FD9-Qwen release to the authorized repository and read it back."""

import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".local/parallel_runs/fd9_qwen"
REPORT = ROOT / "reports/fd9_qwen"
URL = "https://github.com/ChenKaichen-SCUT/Experience-Learning.git"


def git(*args, cwd=ROOT):
    return subprocess.check_output(["git", *map(str, args)], cwd=cwd)


def data(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ready():
    answers = WORK / "system/first-answers-sealed.json"
    grades = WORK / "system/validation-grades.json"
    analysis = WORK / "reviewer/analysis-seal.json"
    return (
        all(p.is_file() for p in (answers, grades, analysis))
        and set(data(answers)["runs"]) == set(data(grades))
        and len(data(grades)) == data(analysis)["all_scored_rows"] == 96
    )


def readback(config, expected, files, *, three_cases=False):
    # A fresh object store prevents local objects or private receipts from satisfying this check.
    tmp_root = (WORK / "tmp").resolve()
    tmp_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="github-final-", dir=tmp_root) as tmp:
        top = Path(tmp).resolve()
        assert top.is_relative_to(tmp_root)
        bare, checkout = top / "remote.git", top / "public"
        git("init", "--quiet", "--bare", bare)
        git(*config, "-C", bare, "fetch", "--quiet", "--depth=1", URL, "refs/heads/main")
        head = git("-C", bare, "rev-parse", "FETCH_HEAD").decode().strip()
        checkout.mkdir()
        archive = git("-C", bare, "archive", "--format=zip", head)
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            assert all((checkout / m.filename).resolve().is_relative_to(checkout) for m in z.infolist())
            z.extractall(checkout)
        for name, digest in files.items():
            assert sha(checkout / name) == digest, name
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        for checkpoint in ("da13534bb8be3963", "6275ae0a72613c74"):
            subprocess.run([sys.executable, str(checkout / "scripts/fd9_qwen_release.py"),
                            "verify-checkpoint", checkpoint], cwd=checkout, env=env, check=True)
        program = "fd9_qwen_three_report.py" if three_cases else "fd9_qwen_release.py"
        subprocess.run([sys.executable, str(checkout / "scripts" / program), "verify"],
                       cwd=checkout, env=env, check=True)
        manifest = "reports/fd9_qwen/three_cases/manifest.json" if three_cases else "reports/fd9_qwen/manifest.json"
        return {"pushed_commit": expected, "observed_main_commit": head, "files_read_back": len(files),
                "final_manifest_sha256": files[manifest]}


def main():
    if not ready():
        raise SystemExit("Full publication requires 96 sealed first attempts, 96 grades and the local paired analysis seal.")
    assert git("branch", "--show-current").decode().strip() == "main"
    assert git("remote", "get-url", "origin").decode().strip().removesuffix(".git") == URL.removesuffix(".git")
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(str(ROOT / d) for d in ("scripts", ".local/fd2/extras", ".local/fd6/deps"))
    manifest = REPORT / "manifest.json"
    action = "verify" if manifest.is_file() else "seal"
    subprocess.run([sys.executable, str(ROOT / "scripts/fd9_qwen.py"), action], cwd=ROOT, env=env, check=True)
    files = dict(data(manifest)["files"])
    files["reports/fd9_qwen/manifest.json"] = sha(manifest)
    approved = ("scripts/fd9_qwen", "tests/test_fd9_qwen", "protocol/fd9_qwen/",
                "assets/fd9_qwen/", "reports/fd9_qwen/")
    assert all(name.startswith(approved) or name == "docs/FINDER_FD9_QWEN3_8B_LOCAL_MIGRATION_GUIDE.md"
               for name in files)
    assert all((ROOT / name).resolve().is_relative_to(ROOT) and sha(ROOT / name) == digest
               for name, digest in files.items())
    proxy = os.environ.get("FD9_QWEN_GIT_PROXY")
    config = ["-c", "http.https://github.com.proxy=" + proxy] if proxy else []
    receipt_path = WORK / "system/github-final.json"
    if receipt_path.is_file():
        previous = data(receipt_path)
        assert previous["final_manifest_sha256"] == sha(manifest)
        checked = readback(config, previous["pushed_commit"], files)
        print("Previously published FD9-Qwen release verified", checked, flush=True)
        return
    paths = sorted(files)
    git("add", "--", *paths)
    staged = subprocess.run(["git", "diff", "--cached", "--quiet", "--", *paths], cwd=ROOT)
    if staged.returncode == 1:
        git("commit", "--only", "-m", "Publish verified FD9-Qwen independent results and local costs", "--", *paths)
    else:
        staged.check_returncode()
    expected = git("rev-parse", "HEAD").decode().strip()
    git(*config, "push", "origin", "HEAD:refs/heads/main")
    receipt = readback(config, expected, files)
    from experiment_runtime.scheduler import publish_bytes
    publish_bytes(receipt_path, (json.dumps(receipt, indent=2) + "\n").encode())
    print("Verified live GitHub release", receipt, flush=True)


if __name__ == "__main__":
    main()
