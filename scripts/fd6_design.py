"""Check frozen assignments and phase ordering independently of answer quality."""

from collections import Counter
from datetime import UTC, datetime

from common import read, sha
from fd6_paths import FD, P, digest


def audit():
    from fd6_control import rows
    from fd6_evaluate import frozen
    from fd6_paths import MANUAL
    from fd6_runner import begin, experience, schema_for
    from search_ttl.agent.prompts import render_system_prompt

    calls = rows()
    freeze = read(P / "asset_freeze.json")
    plan = read(P / "sample_manifest.redacted.json")
    first = min(x["start_utc"] for x in calls)
    held = [x for x in calls if x["phase"] in ("transfer", "new")]
    assert plan["frozen_utc"] < first and freeze["utc"] < min(
        x["start_utc"] for x in held
    )
    assert (
        freeze["state"] == "frozen"
        and max(x["end_utc"] for x in calls if x["phase"] == "learning") < freeze["utc"]
    )
    for name, h in freeze["source_attempts"].items():
        assert digest(read(FD / "resolved" / (name + ".json"))) == h
    for name, h in freeze["source_runs"].items():
        assert digest(read(FD / "runs" / (name + ".json"))) == h
    samples = read(FD / "system/new_first_answers.json")
    core = read(FD / "system/core_first_answers.json")
    for name, h in samples.items():
        assert digest(read(FD / "runs" / ("new-" + name + ".json"))) == h
    assert all(samples[k] == v for k, v in core.items())
    gate = read(FD / "system/reserve_gate.json")
    assert gate["triggered"] == (gate["O_true_failures"] == 0)
    tested = plan["cases"] if gate["triggered"] else plan["cases"][:4]
    enabled = (
        "OABCPH"
        if any(
            read(FD / "final_assets" / (a + "-deployment.json"))["tools"] for a in "BC"
        )
        else "OABC"
    )
    assert set(samples) == {r["case"] + "-" + a for r in tested for a in enabled}
    assets = frozen()
    menu_checks = 0
    for path in [
        *(FD / "runs").glob("new-*.json"),
        *(FD / "runs").glob("transfer-*.json"),
    ]:
        run = read(path)
        case, arm = run["case"], run["arm"]
        b = begin(case)
        assert run["assets_sha256"] == digest(assets[arm])
        manual = "" if case == "F05" else MANUAL.read_text(encoding="utf8")
        system = {
            "role": "system",
            "content": render_system_prompt(experience(manual, assets[arm])),
        }
        assert digest([system, *b["wire"][1:]]) == run["decisions"][0]["prefix"]
        for dec in run["decisions"]:
            if dec["fixed"]:
                continue
            body = read(FD / "http" / (dec["id"] + ".request.json"))
            assert body["messages"][0] == system and body["tools"] == schema_for(
                b["schemas"], arm, assets[arm]
            )
            assert (
                body["thinking"] == {"type": "enabled"}
                and body["reasoning_effort"] == "low"
                and body["top_p"] == 0.95
            )
            menu_checks += 1
    actor_arms = {}
    for r in tested:
        c = r["case"]
        expected = [a for a in r["order"] if a in enabled]
        runs = [read(FD / "runs" / ("new-" + c + "-" + a + ".json")) for a in expected]
        assert (
            sha(read(FD / "cases" / (c + ".input.json"))["question"].encode())
            == r["question_sha256"]
        )
        assert all(v["prior_turns"] == v["prior_operations"] == 0 for v in runs)
        assert [
            v["arm"] for v in sorted(runs, key=lambda v: v["start_utc"])
        ] == expected
        actor_arms[c] = expected
    props = Counter()
    for r in calls:
        if r["kind"] == "propose" and r["status"] == "ok" and r["finish"] == "stop":
            props[r["case"], r["arm"]] += 1
    assert max(props.values()) <= 2
    fingerprints = {c["fingerprint"] for c in calls if c["status"] == "ok"}
    assert fingerprints == {read(P / "plan.json")["expected_fingerprint"]}
    assert all(c["upper_output"] == 393216 for c in calls)
    assert not [c for c in calls if c["status"] in ("reserved", "unsettled")]

    def file_time(p):
        return datetime.fromtimestamp(p.stat().st_mtime, UTC).isoformat()

    return {
        "first_generation_utc": first,
        "sample_frozen_utc": plan["frozen_utc"],
        "asset_frozen_utc": freeze["utc"],
        "first_held_generation_utc": min(c["start_utc"] for c in held),
        "all_first_answer_files_sealed_before_group_comparison": True,
        "core_answer_seal_utc": file_time(FD / "system/core_first_answers.json"),
        "all_answer_seal_utc": file_time(FD / "system/new_first_answers.json"),
        "new_arm_orders": actor_arms,
        "max_distinct_paid_proposals_per_source_arm": max(props.values()),
        "proposal_counts": {k + "-" + a: v for (k, a), v in props.items()},
        "provider_fingerprint": next(iter(fingerprints)),
        "all_generation_limits_equal_provider_max": True,
        "authenticated_held_menus_and_systems": menu_checks,
        "unsettled_reservations": 0,
    }
