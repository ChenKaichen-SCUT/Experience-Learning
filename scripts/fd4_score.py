"""Score persisted anonymous development answers in isolation, using the official BCP parser and template."""

import re

from common import read, sha
from fd2_upstream import evaluation
from fd4_history import history
from fd4_http import payload, save, send
from fd4_paths import FD


def norm(text):
    return re.sub(r"\s+", " ", text.strip()).casefold()


def score(case, arm):
    rid = case + "-" + arm
    path = FD / "runs" / (rid + ".trajectory.json")
    output = FD / "scoring" / (rid + ".judgment.json")
    if not (FD / "review" / (rid + ".blind.json")).exists():
        raise RuntimeError("Freeze answer-blind support before grading")
    run = read(path)
    digest = sha(path.read_bytes())
    if output.exists():
        previous = read(output)
        if previous["trajectory_sha256"] != digest:
            raise ValueError("Final trajectory changed")
        return previous
    final = run["final_text"]
    grade = {
        "trajectory_sha256": digest,
        "answer_sha256": sha(final.encode()) if final else None,
        "correct": None,
        "method": "unknown",
    }
    if run["status"] in ("completed", "budget_final", "natural_no_answer"):
        target = read(history(case) / "scoring" / (case + ".gold.json"))["target"]
        extracted = evaluation("answer_extract").extract_exact_answer(final or "")
        if not final:
            grade.update(correct=False, method="no_visible_answer")
        elif extracted is not None and norm(extracted) == norm(target):
            grade.update(
                correct=True,
                method="normalized_exact",
                extracted_sha256=sha(extracted.encode()),
            )
        else:
            question = read(history(case) / "runs" / (case + ".input.json"))["question"]
            official = evaluation("judge")
            prompt = official.render_grader_prompt(
                question=question, response=final, correct_answer=target
            )
            answer = send(
                "grade-" + rid,
                "judge",
                payload([{"role": "user", "content": prompt}], max_tokens=1536),
                case=case,
                arm=arm,
            )
            choice = answer["choices"][0]
            judged = official.parse_judge_response(
                choice["message"].get("content") or ""
            )
            if not judged["parse_error"] and choice.get("finish_reason") != "length":
                grade.update(
                    correct=judged["correct"],
                    method="isolated_BCP_grader",
                    confidence=judged["confidence"],
                )
            else:
                grade["method"] = "unknown_grader_output"
    save(output, grade)
    print(rid, grade["method"], grade["correct"], flush=True)
    return grade
