"""Original FD9-Qwen grader with the signed three-question answer seal as its admission gate."""

import re

from fd9_qwen_common import HISTORY, WORK, digest, dump, read
from fd9_qwen_model import Capacity, LocalFault
from fd9_qwen_score import support


def grade(b, r, historical=False):
    from fd2_upstream import evaluation
    from fd5_score import norm

    phase = "preflight" if historical else "grading"
    root = HISTORY if historical else WORK
    if not historical:
        sealed = read(WORK / "system/first-three-answers-sealed.json")
        assert len(sealed["runs"]) == 12 and r["run"] in sealed["runs"]
    else:
        assert r["case"].startswith("S")
    alias = "qwen-cal-" + r["run"] if historical else r["run"]
    dest = WORK / "scoring" / (alias + ".verified.json")
    if dest.exists():
        v = read(dest)
        assert v["trajectory_sha256"] == digest(r)
        return v
    q = read(root / "cases" / (r["case"] + ".input.json"))["question"]
    ref = read(root / "scoring" / (r["case"] + ".gold.json"))["target"]
    wire = None
    if (
        not historical
        and r["decisions"]
        and r["status"] in ("completed", "budget_final", "context_final")
        and r["final"].strip()
    ):
        last = r["decisions"][-1]["id"]
        wire = read(WORK / "http" / (last + ".request.json"))["messages"]
    v = support(b, r, root, q, ref, alias, phase, wire)
    correct = None
    method = "technical_unknown"
    abstained = False
    if (
        r["status"] in ("completed", "budget_final", "context_final")
        and r["final"].strip()
    ):
        ans = evaluation("answer_extract").extract_exact_answer(r["final"])
        if ans is not None and norm(ans) == norm(ref):
            correct = True
            method = "normalized_exact"
        else:
            judge = evaluation("judge")
            prompt = judge.render_grader_prompt(
                question=q, response=r["final"], correct_answer=ref
            )
            try:
                from fd9_qwen_actor import ordinary

                data = b.generate(
                    "judge",
                    alias + "-judge",
                    [{"role": "user", "content": prompt}],
                    phase=phase,
                )
                out, finish = ordinary(data["choices"][0])
                j = judge.parse_judge_response(out["content"])
                if not j["parse_error"] and finish == "stop":
                    correct = j["correct"]
                    method = "local_official_BCP_judge"
                    abstained = correct is False and bool(
                        re.fullmatch(
                            r"(?is)(?:unknown|undetermined|unavailable|not (?:found|specified|determined)|unable to determine|cannot determine|no answer|n/?a|unconfirmed)[.! ]*",
                            str(ans or j.get("extracted_final_answer") or "").strip(),
                        )
                    )
                    if correct is False and not ans and not abstained:
                        abstained = bool(
                            re.search(
                                r"(?im)^\s*(?:exact answer\s*:\s*)?(?:I (?:could not|cannot|can.t|was unable to)|(?:unable|not possible) to) (?:determine|identify|verify|find|establish)\b",
                                r["final"],
                            )
                        )
            except (Capacity, LocalFault):
                pass
    return dump(
        dest,
        {
            "run": r["run"],
            "case": r["case"],
            "trajectory_sha256": digest(r),
            "method": method,
            "correct": correct,
            "explicit_abstention": abstained,
            **v,
        },
    )
