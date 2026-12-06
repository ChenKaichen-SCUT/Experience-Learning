"""Run the frozen local FD9 phases and the prospective two-record calibration supplement."""

import os
import subprocess
import sys

from fd9_qwen_common import P, ROOT, WORK, filehash, hermetic, read


def main():
    hermetic()
    if (P / "three_case_stop.json").is_file():
        raise SystemExit("The original queue was closed by the user after three questions. Use fd9_qwen_three.py for their report.")
    deps = ROOT / ".local/fd6/deps"
    assert (deps / "jsonschema/__init__.py").is_file()
    search_paths = os.environ.get("PYTHONPATH", "").split(os.pathsep)
    os.environ["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(
        str(path) for path in (deps, *search_paths) if path
    ))
    registration = read(P / "calibration_supplement.json")
    assert filehash(P / "plan.json") == registration["original_plan_sha256"]
    base = [sys.executable, "-u", str(ROOT / "scripts/fd9_qwen.py")]
    subprocess.run([*base, "reflect-remaining"], cwd=ROOT, check=True)
    followthrough = P / "source_coverage_followthrough.json"
    if followthrough.is_file():
        coverage = ROOT / "scripts/fd9_qwen_history_coverage.py"
        assert filehash(coverage) == read(followthrough)["local_block_runner_sha256"]
        for program in (coverage, ROOT / "scripts/fd9_qwen_source_closing.py"):
            subprocess.run([sys.executable, "-u", str(program)], cwd=ROOT, check=True)
        if (P / "source_index_encoding.json").is_file():
            subprocess.run([sys.executable, "-u", str(ROOT / "scripts/fd9_qwen_source_closing.py"),
                            "--lossless-index"], cwd=ROOT, check=True)
    for phase in ("curate", "freeze-assets", "grade-calibration"):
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
