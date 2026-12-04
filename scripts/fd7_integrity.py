"""Verify clean branches, source-only learner context, different-arm independence and conditional admission."""

import json
from collections import Counter
from fd6_runner import EMPTY
from fd7_cases import learner_packet
from fd7_paths import ARMS, FD, FAULT, P, read, sha, digest
from fd7_evaluate import deployed
from fd7_learn import D, common_messages, test_summary
from fd7_replay import reference
from fd7_study import fixed_dispatch


def asset_for(r):
    k = r["run"]
    if k.startswith("new-"):
        return deployed("F04", r["arm"])
    if k.startswith("transfer-"):
        return deployed("F04" if r["case"] in FAULT else "T07", r["arm"])
    if k.endswith("-future-O") or k.startswith("baseline-"):
        return EMPTY
    ident = "-".join(k.split("-")[:3])
    p = D / (ident + ".tests.json")
    if p.is_file():
        return read(p)["asset"]
    # Allows in-progress verification before the candidate controller seals the combined test.
    from fd6_assets import assemble

    q = read(D / (ident + ".proposal.json"))
    return assemble(EMPTY, q["changes"], r["arm"], ident.split("-")[0])[0]


def isolation(calls):
    lock = read(P / "asset_freeze.json")
    plan = read(P / "plan.json")
    assert plan["prompts"] == {
        p.name: sha(p.read_bytes()) for p in (P / "prompts").glob("*.txt")
    }
    for method, old in [("B", "B"), ("D", "C")]:
        assert (P / "prompts" / (method + ".txt")).read_bytes() == (
            P.parent / "fd6/prompts" / (old + ".txt")
        ).read_bytes()
    call_by_id = {c["id"]: c for c in calls}
    human_code = reference()["code"]
    counts = Counter()

    def wire(k):
        k = k + "-technical" if k + "-technical" in call_by_id else k
        return read(FD / "http" / (k + ".request.json"))["messages"]

    for p in sorted(D.glob("*.outcome.json")):
        record = read(p)
        k = record["id"]
        case, arm = record["case"], record["arm"]
        base = common_messages(case, arm)
        pl = read(D / (k + ".plan.json"))
        prop = read(D / (k + ".proposal.json"))
        test = read(D / (k + ".tests.json"))
        pre = read(D / (k + ".pretest.json"))
        obs = read(D / (k + ".observation.json"))
        assert (
            pre["proposal_sha256"] == digest(prop)
            and digest(pre) == record["pretest_sha256"]
            and pre["utc"]
            <= test["started_utc"]
            <= test["end_utc"]
            <= record["end_utc"]
            <= lock["utc"]
        )
        prior = []
        for j in range(1, record["slot"]):
            own = k[:-1] + str(j)
            prior.append(
                {
                    "own_candidate": read(D / (own + ".proposal.json")),
                    "actual_test_results": test_summary(
                        read(D / (own + ".tests.json"))
                    ),
                    "own_review": read(D / (own + ".review.json")),
                }
            )
        for phase in ("plan", "proposal", "review"):
            hist = wire(k + "-" + phase)
            assert hist[:2] == base
            pos = 2
            if prior:
                assert json.loads(hist[pos]["content"]) == {
                    "previous_own_attempts": prior
                }
                pos += 1
            assert json.loads(hist[1]["content"])["active_assets"] == EMPTY
            assert len(hist) == pos + (1 if phase == "plan" else 2)
            if phase == "proposal":
                assert json.loads(hist[pos]["content"]) == {
                    "own_check": pl,
                    "actual_check": {
                        key: v
                        for key, v in obs.items()
                        if key in ("result", "error", "skipped")
                    },
                }
            if phase == "review":
                feedback = json.loads(hist[pos]["content"])
                assert feedback == {
                    "own_plan": pl,
                    "own_candidate": prop,
                    "actual_test_results": test_summary(test),
                    "remaining_revisions": 3 - record["slot"],
                }
            source = learner_packet(case)
            assert "target" not in source
            assert all(
                "reasoning_content" not in e["assistant"]
                for e in source["trajectory"]
                if e.get("assistant")
            )
            # Compare controller-provided material (the learner can independently produce equivalent code).
            assert human_code not in str(hist[0]["content"]) and human_code not in str(
                source
            )
            counts["learner_contexts"] += 1
        counts["pretest_then_observation"] += 1
        assert record["proposal_sha256"] == digest(prop) and lock["all_candidates"][
            p.stem
        ] == digest(record)
    for case, n in (("F04", 3), ("T07", 1)):
        for a in ARMS:
            for i in range(1, n + 1):
                k = f"{case}-{a}{i}"
                s = read(FD / "frozen" / (k + ".json"))
                assert lock["cold_start_records"][k] == digest(s)
                if i == 1:
                    assert deployed(case, a) == s["assets"]
                counts["cold_sessions"] += 1
    gate = read(FD / "system/transfer_end.json")
    first = read(FD / "system/first_answers.json")
    sample = read(P / "sample_manifest.redacted.json")
    assert (
        gate["frozen_assets_sha256"] == digest(lock)
        and any(gate["qualifying_held_cases"].values())
        == gate["new_gate"]
        == first["started"]
    )
    for c in calls:
        k = c.get("run") or ""
        if k.startswith("transfer-"):
            assert c["start_utc"] >= lock["utc"]
        if k.startswith("new-"):
            assert c["start_utc"] >= gate["utc"]
            if c["kind"] in ("actor", "terminal"):
                assert c["end_utc"] <= first["utc"]
            else:
                assert c["start_utc"] >= first["utc"]
        if c["phase"] == "postfreeze_audit":
            assert c["start_utc"] >= lock["utc"]
    if first["started"]:
        assert len(first["runs"]) == 24
        for c in sample["cases"]:
            last = gate["utc"]
            for a in c["order"]:
                k = c["case"] + "-" + a
                r = read(FD / "runs" / ("new-" + k + ".json"))
                assert (
                    digest(r) == first["runs"][k]
                    and r["prior_operations"] == r["prior_turns"] == 0
                    and r["start_utc"] >= last
                )
                last = r["end_utc"]
    else:
        assert (
            not first["runs"]
            and not list((FD / "runs").glob("new-*.json"))
            and not (FD / "system/val_loaded.json").exists()
        )
    for p in sorted((FD / "frozen").glob("transfer-*.json")):
        z = read(p)
        if z["family"] == "flow" and z["actual"]:
            assert z["dispatch"] == fixed_dispatch(z["actual"])
            counts["real_followups_of_fixed_batches"] += 1
    return dict(counts)
