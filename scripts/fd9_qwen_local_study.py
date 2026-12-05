"""Run the frozen local FD9 phases and the prospective two-record calibration supplement."""

import subprocess
import sys

from fd9_qwen_common import P, ROOT, WORK, filehash, hermetic, read


def main():
    hermetic()
    registration = read(P / "calibration_supplement.json")
    assert filehash(P / "plan.json") == registration["original_plan_sha256"]
    base = [sys.executable, "-u", str(ROOT / "scripts/fd9_qwen.py")]
    for phase in ("reflect-remaining", "curate", "freeze-assets", "grade-calibration"):
        subprocess.run([*base, phase], cwd=ROOT, check=True)
    supplement = WORK / "system/grader-calibration-unsupported.json"
    if not supplement.is_file():
        subprocess.run(
            [
                sys.executable,
                "-u",
                str(ROOT / "scripts/fd9_qwen_calibration_supplement.py"),
                "run",
            ],
            cwd=ROOT,
            check=True,
        )
    checked = read(supplement)
    assert checked["registration_sha256"] == filehash(P / "calibration_supplement.json")
    assert {r["source"] for r in checked["rows"]} == set(registration["supplement"])
    for phase in ("evaluate", "grade-new", "analyze"):
        subprocess.run([*base, phase], cwd=ROOT, check=True)
    print("Completed FD9-Qwen local study phases", flush=True)


if __name__ == "__main__":
    main()
