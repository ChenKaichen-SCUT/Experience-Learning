"""Validate evidence addresses in retrospective human coding; derive distinct-question denominators."""

from common import table
from fd9_common import FD, R, array, read, source_seal


def original_addresses():
    lookup = {}
    for p in (FD / "runs").glob("*.json"):
        run = read(p)
        for o in run["ops"]:
            lookup[o["id"]] = (run["case"], run["run"], o["step"])
        for d in run["decisions"]:
            lookup[d["id"]] = (run["case"], run["run"], None)
    return lookup


def check_source():
    addresses = original_addresses()
    cases = {r["case"] for r in source_seal()["rows"]}
    themes = read(R / "source_opportunity_coding.json")
    rows = []
    roles = (
        "supports",
        "failed_without_support",
        "successful_counterexamples",
        "other_opportunity",
    )
    for t in themes:
        sets = {k: {v["case"] for v in t[k]} for k in roles}
        for k in roles:
            for v in t[k]:
                assert (
                    v["case"] in cases
                    and v["events"]
                    and all(addresses[e][0] == v["case"] for e in v["events"])
                )
        opp = set.union(*sets.values())
        absent = set(t["confirmed_absent_cases"])
        assert not (opp & absent) and (opp | absent) <= cases
        rows.append(
            {
                "theme": t["theme"],
                "opportunity_definition": t["opportunity_definition"],
                "all_source_questions": len(cases),
                "verified_opportunity_questions": len(opp),
                "support_questions": len(sets["supports"]),
                "support_cases": " ".join(sorted(sets["supports"])),
                "failure_without_support_cases": " ".join(
                    sorted(sets["failed_without_support"])
                ),
                "successful_counterexample_cases": " ".join(
                    sorted(sets["successful_counterexamples"])
                ),
                "confirmed_absent": len(absent),
                "opportunity_unknown": len(cases - opp - absent),
                "recurring_at_two_independent_questions": len(sets["supports"]) >= 2,
                "tools_sufficient_for_action": t["tools_sufficient_for_action"],
                "alternative": t["alternative"],
            }
        )
    fields = [
        "theme",
        "opportunity_definition",
        "all_source_questions",
        "verified_opportunity_questions",
        "support_questions",
        "support_cases",
        "failure_without_support_cases",
        "successful_counterexample_cases",
        "confirmed_absent",
        "opportunity_unknown",
        "recurring_at_two_independent_questions",
        "tools_sufficient_for_action",
        "alternative",
    ]
    table(R / "source_behavior_counts.csv", fields, rows)
    return rows


def check_reviews():
    rows = check_source()
    addresses = original_addresses()
    bullets = {r["bullet"]: r for r in array(R / "experience_provenance.jsonl")}
    chosen = {
        (r["case"], r["contrast"]): r
        for r in array(R / "new_behavior_evidence.redacted.jsonl")
    }
    notes = read(R / "new_opportunity_coding.json")
    assert len(notes) == len(chosen) and {
        (r["case"], r["contrast"]) for r in notes
    } == set(chosen)
    for r in notes:
        c = r["case"]
        official = chosen[c, r["contrast"]]
        assert r["outcome"] == official["outcome"] and r["level"] in ("E0", "E1", "E2")
        assert (
            all(addresses[e][0] == c for e in r["events"])
            and set(r["applicable_bullets"]) <= bullets.keys()
        )
        if r["level"] in ("E1", "E2"):
            assert r["events"] and r["observed_difference"]
        if r["level"] == "E2":
            assert (
                r["applicable_bullets"]
                and r["alternative"]
                and r["field_event"] in r["events"]
            )
            ee = r["field_event"]
            assert addresses[ee][1] == c + "-L"
            assert any(
                w["role"] == "field" and w["first"]["key"].split("-r")[0] == ee
                for w in read(FD / "scoring" / (c + "-L.verified.json"))["witnesses"]
            )
    return rows, notes
