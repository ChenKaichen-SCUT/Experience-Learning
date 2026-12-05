"""Prospective additional local grading of all historically correct, unsupported source cases."""

import argparse

from fd9_qwen_common import (
    HISTORY,
    ORIGINAL,
    P,
    ROOT,
    WORK,
    dump,
    filehash,
    host,
    read,
    setup,
    utc,
    verified_freeze,
)
from fd9_qwen_model import records, serve
from fd9_qwen_protocol import check
from fd9_qwen_score import CALIBRATION, grade
from fd9_qwen_telemetry import monitor


def before_validation():
    if (
        any((WORK / "cases").glob("V*.input.json"))
        or any((WORK / "scoring").glob("V*.gold.json"))
        or any(r["phase"] == "validation" for r in records())
    ):
        raise RuntimeError(
            "Prospective calibration requires validation questions and answers to remain sealed"
        )


def register():
    path = P / "calibration_supplement.json"
    if path.is_file():
        return read(path)
    before_validation()
    assert not any((WORK / "scoring").glob("qwen-cal-*.verified.json"))
    core = list(CALIBRATION)
    sources = {}
    for row in read(ORIGINAL / "source_seal.json")["rows"]:
        for i in row["scores"]:
            f = HISTORY / "scoring" / (i + ".verified.json")
            s = read(f)
            sources[i] = {
                "correct": s["correct"],
                "field": s["field"],
                "score_sha256": filehash(f),
            }
    eligible = sorted(
        i
        for i, v in sources.items()
        if v["correct"] is True and v["field"] == "unsupported"
    )
    assert (
        len(sources) == 90
        and eligible == ["S28-r1", "S28-r3"]
        and set(core).isdisjoint(eligible)
    )
    return dump(
        path,
        {
            "utc": utc(),
            "precedes_any_local_calibration_and_validation": True,
            "original_plan_sha256": filehash(P / "plan.json"),
            "original_eight": core,
            "reason": "The original eight contain no historically correct answer with an unsupported field. Both such records among all 90 frozen source attempts come from S28.",
            "selection": "Complete previously unrepresented stratum: historical correct=True and field=unsupported. Both examples from the same historical question.",
            "supplement": {i: sources[i]["score_sha256"] for i in eligible},
            "frozen_original_grader_sha256": filehash(
                ROOT / "scripts/fd9_qwen_score.py"
            ),
            "supplement_code_sha256": filehash(
                ROOT / "scripts/fd9_qwen_calibration_supplement.py"
            ),
            "effect_on_actors_and_assets": "None. Use identical local scoring code and retain the original eight as the primary calibration. The two extra old receipts remain a separately reported sensitivity check; no actor reruns or changes to source grades.",
            "outcome_blinding": "Registered before local calibration, validation question release and validation grading.",
        },
    )


def run():
    before_validation()
    v = read(P / "calibration_supplement.json")
    assert (
        filehash(ROOT / "scripts/fd9_qwen_calibration_supplement.py")
        == v["supplement_code_sha256"]
    )
    assert filehash(P / "plan.json") == v["original_plan_sha256"] and v[
        "original_eight"
    ] == list(CALIBRATION)
    assert len(read(WORK / "system/grader-calibration.json")) == len(CALIBRATION)
    verified_freeze()
    m = check()
    assert m["config"] == read(WORK / "system/selected-profile.json")["config"]
    done = WORK / "system/grader-calibration-unsupported.json"
    if done.is_file():
        return read(done)
    result = []
    with (
        monitor("grade-unsupported-calibration"),
        serve(m["config"], "grade-unsupported-calibration") as (b, identity),
    ):
        assert identity["template_sha256"] == m["template_sha256"]
        for i, h in v["supplement"].items():
            f = HISTORY / "scoring" / (i + ".verified.json")
            old = read(f)
            assert (
                filehash(f) == h
                and old["correct"] is True
                and old["field"] == "unsupported"
            )
            new = grade(b, read(HISTORY / "runs" / (i + ".json")), True)
            result.append(
                {
                    "source": i,
                    "historical": {
                        k: old[k] for k in ("correct", "field", "relations")
                    },
                    "local": {k: new[k] for k in ("correct", "field", "relations")},
                    "method": new["method"],
                    "chunked": bool(new["chunks"]),
                    "private_local_grade_sha256": filehash(
                        WORK / "scoring" / ("qwen-cal-" + i + ".verified.json")
                    ),
                }
            )
            print("additional blind local calibration", i, flush=True)
    before_validation()
    return dump(
        done,
        {
            "registration_sha256": filehash(P / "calibration_supplement.json"),
            "rows": result,
            "historical_questions": 1,
        },
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("register", "run"))
    a = cli.parse_args()
    setup()
    if a.action == "register":
        from fd9_qwen_common import hermetic

        hermetic()
        register()
    else:
        with host():
            run()
