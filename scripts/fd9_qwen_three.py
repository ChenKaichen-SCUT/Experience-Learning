"""Close the user-selected three-question FD9-Qwen study using existing trajectories only."""

import argparse
import inspect
from collections import Counter

from fd9_qwen_common import (
    HISTORY,
    P,
    ROOT,
    WORK,
    digest,
    dump,
    filehash,
    hermetic,
    host,
    read,
    slots,
    utc,
    verified_freeze,
)

CASES = ("V01", "V02", "V03")
STOP = P / "three_case_stop.json"
SEAL = WORK / "system/first-three-answers-sealed.json"
GRADES = WORK / "system/three-case-grades.json"
REVIEW = WORK / "reviewer/three-case-analysis.json"


def selected_slots():
    rows = [s for s in slots() if s["case"] in CASES]
    assert rows == slots()[:12] and Counter(s["case"] for s in rows) == {
        c: 4 for c in CASES
    }
    return rows


def run_ids():
    return [f"qwen-{s['case']}-{s['arm']}" for s in selected_slots()]


def verify_scoring_function():
    import fd9_qwen_score
    import fd9_qwen_three_score

    old = inspect.getsource(fd9_qwen_score.grade)
    new = inspect.getsource(fd9_qwen_three_score.grade)
    path = '"system/first-answers-sealed.json"'
    size = 'len(sealed["runs"]) == 96'
    assert old.count(path) == old.count(size) == 1
    assert new == old.replace(path, '"system/first-three-answers-sealed.json"').replace(
        size, 'len(sealed["runs"]) == 12'
    )


def stop_and_seal():
    from fd9_qwen_model import records

    verified_freeze()
    verify_scoring_function()
    ids = run_ids()
    hashes = {i: filehash(WORK / "runs" / (i + ".json")) for i in ids}
    if not STOP.exists():
        assert not list((WORK / "scoring").glob("V*.gold.json"))
        assert not list((WORK / "scoring").glob("qwen-V*.verified.json"))
        assert not (WORK / "system/first-answers-sealed.json").exists()
        calls = [r for r in records() if r["phase"] == "validation"]
        outside = [r for r in calls if r["id"].rsplit("-", 1)[0] not in hashes]
        closed = sorted(
            f.stem for f in (WORK / "runs").glob("qwen-V*.json") if f.stem not in hashes
        )
        dump(
            STOP,
            {
                "study": "FD9-Qwen",
                "utc": utc(),
                "reason": "User requested stopping after three questions.",
                "selected_cases_in_original_order": list(CASES),
                "included_attempts": hashes,
                "original_plan_sha256": filehash(P / "plan.json"),
                "asset_freeze_sha256": filehash(P / "asset_freeze.json"),
                "frozen_grader_sha256": filehash(ROOT / "scripts/fd9_qwen_score.py"),
                "scoped_grader_sha256": filehash(
                    ROOT / "scripts/fd9_qwen_three_score.py"
                ),
                "scope_at_stop": {
                    "original_questions": 24,
                    "planned_slots": 96,
                    "included_questions": 3,
                    "included_slots": 12,
                    "validation_questions_already_released": len(
                        list((WORK / "cases").glob("V*.input.json"))
                    ),
                    "reference_files_released": 0,
                    "independent_grades_opened": 0,
                    "excluded_saved_runs": closed,
                    "excluded_received_decisions": sum(
                        bool(r.get("response_sha256")) for r in outside
                    ),
                    "excluded_requests_without_durable_response": [
                        r["id"] for r in outside if not r.get("response_sha256")
                    ],
                    "slots_with_no_submitted_decision": 96
                    - len({r["id"].rsplit("-", 1)[0] for r in calls}),
                },
                "score_release": "Only the selected 12 sealed attempts unlock their three reference answers. No subsequent actor calls.",
            },
        )
    stop = read(STOP)
    assert stop["included_attempts"] == hashes and stop[
        "scoped_grader_sha256"
    ] == filehash(ROOT / "scripts/fd9_qwen_three_score.py")
    assert stop["frozen_grader_sha256"] == filehash(ROOT / "scripts/fd9_qwen_score.py")
    seal = dump(
        SEAL, {"utc": stop["utc"], "scope_sha256": filehash(STOP), "runs": hashes}
    )
    assert set(seal["runs"]) == set(ids)
    return seal


def release_three_references():
    from fd9_sample import decrypt

    seal = stop_and_seal()
    assert all(
        filehash(WORK / "runs" / (i + ".json")) == h for i, h in seal["runs"].items()
    )
    source = HISTORY / "custodian/selected.enc.json"
    assert filehash(source) == read(P / "source_import.lock.json")["custodian_file"]
    data = read(source)
    for case in CASES:
        dump(
            WORK / "scoring" / (case + ".gold.json"),
            {"target": decrypt(data[case]["answer"])},
        )
    assert {p.name for p in (WORK / "scoring").glob("V*.gold.json")} == {
        c + ".gold.json" for c in CASES
    }


def run():
    from fd9_qwen import selected
    from fd9_qwen_model import serve
    from fd9_qwen_protocol import check
    from fd9_qwen_telemetry import monitor

    with host():
        from fd9_qwen_analysis import all_rows, dossier, pairing
        from fd9_qwen_three_score import grade

        release_three_references()
        config, _ = selected()
        model = check()
        assert config == model["config"]
        if GRADES.exists() and REVIEW.exists():
            return
        with (
            monitor("three-case-scoring-and-review"),
            serve(config, "three-case-scoring-and-review") as (backend, identity),
        ):
            assert (
                identity["template_sha256"] == model["template_sha256"]
                and identity["actual_slot_context"] == model["n_ctx_per_slot"]
            )
            for i in run_ids():
                grade(backend, read(WORK / "runs" / (i + ".json")))
                print("closed local grade", i, flush=True)
            scores = {
                i: filehash(WORK / "scoring" / (i + ".verified.json"))
                for i in run_ids()
            }
            dump(GRADES, {"answer_seal_sha256": filehash(SEAL), "grades": scores})
            rows = [r for r in all_rows() if r["case"] in CASES]
            assert len(rows) == 12 and all(r["graded"] for r in rows)
            _, pairs = pairing(rows)
            # The original case review includes primary controls and both comparisons' discordances.
            review_pairs = [
                p
                for p in pairs
                if p["left"] == "L-T"
                and (
                    (
                        p["right"] in ("K", "F")
                        and p["correct"] in ("rescued", "regressed")
                    )
                    or (
                        p["right"] == "K"
                        and p["correct"] in ("both_correct", "both_wrong")
                    )
                )
            ]
            cases = {}
            for pair in review_pairs:
                item = dossier(backend, pair)
                name = "-".join([pair["case"], pair["left"], pair["right"]])
                cases[name] = digest(item)
                print("closed local comparison", name, flush=True)
            dump(
                REVIEW,
                {
                    "grade_seal_sha256": filehash(GRADES),
                    "n_independent_questions": 3,
                    "all_scored_rows": len(rows),
                    "cases": cases,
                },
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("seal", "grade-and-review"))
    action = parser.parse_args().action
    hermetic()
    if action == "seal":
        stop_and_seal()
        print(
            "Sealed 12 existing answers from the first three questions; references still private."
        )
    else:
        run()
