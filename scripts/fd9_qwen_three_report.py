"""Build and publicly verify the FD9-Qwen three-question closeout."""

import argparse
from collections import Counter, defaultdict

import fd9_qwen_release as release

ROOT, P, R, WORK = release.ROOT, release.P, release.R, release.WORK
OUT = R / "three_cases"
read, hashfile, lines = release.read, release.hashfile, release.lines
CASES = ("V01", "V02", "V03")
ARMS = ("N", "K", "F", "L-T")


def source_class(call):
    if call["phase"] == "validation":
        return (
            "selected_first_attempts"
            if call["id"].split("-")[1] in CASES
            else "excluded_fourth_question"
        )
    if call["phase"] == "grading":
        return "selected_local_grading"
    if call["phase"] == "analysis":
        return "selected_local_paired_review"
    if call["id"].startswith("qwen-cal-"):
        return "historical_local_calibration"
    if call["phase"] == "learning":
        return "local_source_learning"
    return "engineering_and_preflight"


def ledger(calls):
    groups = defaultdict(list)
    for r in calls:
        groups[source_class(r)].append(r)

    def totals(items):
        timings = [r["timings"] for r in items if r.get("timings")]

        def tokens_per_second(token_key, time_key):
            milliseconds = sum(t.get(time_key, 0) for t in timings)
            return (
                round(
                    1000 * sum(t.get(token_key, 0) for t in timings) / milliseconds, 4
                )
                if milliseconds
                else None
            )

        return {
            "requests": len(items),
            "responses": sum(bool(r.get("response_sha256")) for r in items),
            "known_prompt_tokens": sum(
                r.get("usage", {}).get("prompt_tokens", 0) for r in items
            ),
            "known_generated_tokens": sum(
                r.get("usage", {}).get("completion_tokens", 0) for r in items
            ),
            "without_usage_receipt": [r["id"] for r in items if not r.get("usage")],
            "prefill_tokens_per_s": tokens_per_second("prompt_n", "prompt_ms"),
            "decode_tokens_per_s": tokens_per_second("predicted_n", "predicted_ms"),
            "closed_request_wall_union_s": release.interval_union(
                (r["start_utc"], r.get("end_utc")) for r in items
            ),
            "accumulated_closed_response_s": round(
                sum(r.get("seconds", 0) for r in items), 4
            ),
            "remote_model_calls": sum(r["remote_requests"] for r in items),
            "remote_api_usd": sum(r["remote_api_cost"] for r in items),
        }

    imported = read(P / "source_import.lock.json")
    return {
        "local": totals(calls),
        "by_role_and_scope": {s: totals(v) for s, v in groups.items()},
        "historical_DeepSeek": {
            "closed_requests": imported["historical_bills"],
            "usd": imported["historical_usd"],
            "tokens": imported["historical_tokens"],
            "validation_first_attempts": 0,
        },
        "electricity_kwh": None,
        "unit": "Wall unions count overlapping closed intervals once. Usage missing for the interrupted excluded request is unknown.",
    }


def branch_audit(rows, calls, stop):
    from fd9_qwen_common import digest, sha
    from fd9_qwen_three import GRADES, SEAL

    included = read(SEAL)["runs"]
    assert included == stop["included_attempts"] and set(read(GRADES)["grades"]) == set(
        included
    )
    frozen = read(P / "asset_freeze.json")["arms"]
    ids = {r["id"]: r for r in calls}
    boundary = release.utc_seconds(stop["utc"])
    for v in calls:
        if v["phase"] == "validation":
            assert release.utc_seconds(v["start_utc"]) < boundary
        if v["phase"] in ("grading", "analysis"):
            assert release.utc_seconds(v["start_utc"]) >= boundary
            assert any(
                v["id"].startswith(f"qwen-{c}-")
                or v["id"].startswith(f"qwen-review-{c}-")
                for c in CASES
            )
    users = defaultdict(set)
    totals = Counter()
    spans = []
    for row in rows:
        name, case, arm = row["run"], row["case"], row["arm"]
        run = read(WORK / "runs" / (name + ".json"))
        assert hashfile(WORK / "runs" / (name + ".json")) == included[name]
        assert row["grade_sha256"] == read(GRADES)["grades"][name]
        assert run["config_sha256"] == digest(read(P / "model.lock.json")["config"])
        assert 0 <= run["turns"] <= 50 and 0 <= run["operations"] <= 50
        spans.append((run["start_utc"], run["end_utc"]))
        for d in run["decisions"]:
            wire = read(WORK / "http" / (d["id"] + ".request.json"))
            msg = wire["messages"]
            assert digest(msg[:2]) == run["base_sha256"]
            assert sha(msg[0]["content"].encode()) == frozen[arm]["system_sha256"]
            users[case].add(digest(msg[1]))
            if ids[d["id"]]["role"] == "actor":
                assert digest(wire["tools"]) == run["schemas_sha256"]
            totals["decisions"] += 1
            totals["projected_decisions"] += bool(d["projection"])
        seen, turn = set(), None
        for o in run["ops"]:
            raw = read(WORK / "receipts" / (o["id"] + ".json"))
            req = raw["request"]
            assert o["arm"] == arm and o["case"] == case and o["run"] == name
            assert (
                digest(raw) == o["receipt_sha256"]
                and sha(raw["text"].encode()) == o["visible_sha256"]
            )
            if o["turn"] != turn:
                before, turn = frozenset(seen), o["turn"]
            assert digest(sorted(before)) == req["seen_sha256"]
            if o["ok"] and o["name"] == "read_document":
                assert str(req["args"]["docid"]) in before
            if o["ok"] and o["name"] == "search":
                seen.update(str(d["docid"]) for d in raw["docs"])
            next_decision = run["decisions"][o["turn"]]
            next_wire = read(WORK / "http" / (next_decision["id"] + ".request.json"))
            replies = [
                m
                for m in next_wire["messages"]
                if m.get("role") == "tool" and m.get("tool_call_id") == req["call_id"]
            ]
            assert len(replies) == 1 and replies[0]["content"] == raw["text"]
            totals["matching_native_tool_replies"] += 1
    assert set(users) == set(CASES) and all(len(v) == 1 for v in users.values())
    assert {p.name for p in (WORK / "scoring").glob("V*.gold.json")} == {
        c + ".gold.json" for c in CASES
    }
    assert {
        p.name.removesuffix(".verified.json")
        for p in (WORK / "scoring").glob("qwen-V*.verified.json")
    } == set(included)
    assert not (WORK / "system/first-answers-sealed.json").exists()
    return {
        "included_runs": len(rows),
        "shared_question_across_four_arms": sorted(users),
        "totals": dict(totals),
        "actor_wall_elapsed_s": round(
            max(release.utc_seconds(b) for _, b in spans)
            - min(release.utc_seconds(a) for a, _ in spans),
            4,
        ),
        "actor_run_wall_union_s": release.interval_union(spans),
        "reference_files_released": len(CASES),
        "validation_actor_requests_after_stop": 0,
        "final_original_96_seal_present": False,
    }


def behavioral_pairs(rows, operations):
    """Compare recorded search returns and exact field visibility without issuing tool calls."""
    from fd9_qwen_protocol import COMPARISONS

    by_arm = {(r["case"], r["arm"]): r for r in rows}
    grouped = defaultdict(list)
    for op in operations:
        grouped[op["case"], op["arm"]].append(op)
    result = []
    for case in CASES:
        # F/N was inspected after observing V02. Apply the same descriptive
        # document lookup to all three cases without adding a performance test.
        for left, right in (*COMPARISONS, ("F", "N")):
            sides, first_search = [], []
            for own, other in ((left, right), (right, left)):
                row = by_arm[case, own]
                ops = grouped[case, own]
                first_search.append(
                    next(
                        (op for op in ops if op["name"] == "search" and op["ok"]), None
                    )
                )
                fields = [w for w in row["witnesses"] if w["role"] == "field"]
                first = min(fields, key=lambda w: w["step"]) if fields else None
                sides.append(
                    {
                        "arm": own,
                        "field_verdict": row["field"],
                        "relations": row["relations"],
                        "tools_in_order": [op["name"] for op in ops],
                        "first_field_position": {
                            k: first[k]
                            for k in (
                                "event",
                                "step",
                                "rank",
                                "page",
                                "visible_on_final",
                            )
                        }
                        if first
                        else None,
                        "same_field_in_other_arm": release.other_branch_field_position(
                            case, own, other, first
                        )
                        if first
                        else None,
                    }
                )
            a, b = first_search
            left_docs, right_docs = (
                [r["document_sha256"] for r in op["ranks"]] if op else []
                for op in first_search
            )
            result.append(
                {
                    "case": case,
                    "left": left,
                    "right": right,
                    "comparison_scope": "prespecified"
                    if (left, right) in COMPARISONS
                    else "posthoc_document_lookup_only",
                    "branches": sides,
                    "identical_first_search_arguments": a["args_sha256"]
                    == b["args_sha256"]
                    if a and b
                    else None,
                    "identical_first_ranked_list": left_docs == right_docs
                    if a and b
                    else None,
                    "shared_docs_in_first_ranked_lists": len(
                        set(left_docs) & set(right_docs)
                    )
                    if a and b
                    else None,
                }
            )
    return result


def build():
    import os
    import re
    import subprocess
    import sys

    from fd9_qwen_analysis import all_rows, pairing
    from fd9_qwen_common import historical, verified_freeze
    from fd9_qwen_report_zh import case_text
    from fd9_qwen_three import GRADES, REVIEW, SEAL, STOP, verify_scoring_function
    from fd9_qwen_protocol import check
    from experiment_runtime.scheduler import publish_bytes
    import psutil

    assert read(REVIEW)["all_scored_rows"] == 12 and read(REVIEW)[
        "grade_seal_sha256"
    ] == hashfile(GRADES)
    verify_scoring_function()
    check()
    verified_freeze()
    assert read(GRADES)["answer_seal_sha256"] == hashfile(SEAL)
    stop = read(STOP)
    all_slots = all_rows()
    rows = [r for r in all_slots if r["case"] in CASES]
    assert len(rows) == 12 and all(r["graded"] and r["sealed"] for r in rows)
    comp, pairs = pairing(rows)
    comp["unit"] = (
        "Three independent validation questions, four first attempts each. Each paired comparison has three questions."
    )
    calls = release.public_calls()
    metrics = release.runtime(calls)
    cost = ledger(calls)
    audit = branch_audit(rows, calls, stop)
    old = historical()
    release.verify_deployment()
    audit.update(
        {
            "source_runs_reverified": len(old["sources"]),
            "source_reviews_reverified": len(old["reviews"]),
            "historical_paid_wires_reverified": old["historical_bills"],
            "retrieval_and_generator_bytes_reverified": True,
            "owned_listeners_after_finish": [
                c.laddr.port
                for c in psutil.net_connections("tcp")
                if c.status == "LISTEN" and c.laddr.port in (18081, 18082)
            ],
        }
    )
    assert not audit["owned_listeners_after_finish"]
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        str(ROOT / p) for p in ("scripts", ".local/fd2/extras", ".local/fd6/deps")
    )
    suite = subprocess.run(
        [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            "tests",
            "-p",
            "test_fd9_qwen*.py",
            "-q",
        ],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    match = re.search(r"Ran (\d+) tests?", suite.stderr + suite.stdout)
    assert match and (suite.stderr + suite.stdout).strip().endswith("OK")
    audit["offline_regression_tests_passed"] = int(match.group(1))
    projections = release.projection_records(rows, calls)
    operations = release.public_operations(rows)
    reviews = release.cases()
    assert all(v["case"] in CASES for v in reviews)
    coverage = release.grading_coverage()
    assert sum(r["scope"] == "independent_validation" for r in coverage) == 12
    schedule = []
    for v in all_slots:
        included = v["case"] in CASES
        state = (
            "included_scored"
            if included
            else "excluded_preexisting_answer"
            if v["sealed"]
            else "interrupted_by_user"
            if v["started"]
            else "not_started"
        )
        schedule.append(
            {"case": v["case"], "arm": v["arm"], "run": v["run"], "state": state}
        )
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in (
        ("comparison_summary", comp),
        ("runtime_metrics", metrics),
        ("cost_summary", cost),
        ("hardware_preflight", release.preflight()),
        ("branch_verification", audit),
    ):
        release.dump_json(OUT / (name + ".json"), data)
    for name, data in (
        (
            "new_task_results",
            [
                {k: v for k, v in row.items() if k != "final_answer_sha256"}
                for row in rows
            ],
        ),
        ("validation_slots", schedule),
        ("paired_results", pairs),
        ("calls.redacted", calls),
        ("learning_receipts.redacted", release.learning()),
        ("context_attempts.redacted", projections),
        ("tool_calls.redacted", operations),
        ("behavior_comparison", behavioral_pairs(rows, operations)),
        ("review_cases.redacted", reviews),
        ("grader_coverage.redacted", coverage),
    ):
        release.write_lines(OUT / (name + ".jsonl"), data)
    publish_bytes(OUT / "qualitative_cases.md", case_text(reviews, rows).encode())
    print(
        "Wrote redacted data for",
        len(rows),
        "selected attempts,",
        len(reviews),
        "local paired reviews.",
    )


def seal():
    from fd9_qwen_three import STOP

    assert (R / "summary.md").is_file() and (OUT / "branch_verification.json").is_file()
    release.privacy_check(three_cases=True)
    public = set(release.public_files()) | {
        f for f in OUT.iterdir() if f.is_file() and f.name != "manifest.json"
    }
    release.dump_json(
        OUT / "manifest.json",
        {
            "study": "FD9-Qwen",
            "scope": "user_closed_after_three_questions",
            "original_24_question_experiment_completed": False,
            "revised_three_question_scope_completed": True,
            "scope_sha256": hashfile(STOP),
            "files": {release.rel(p): hashfile(p) for p in sorted(public)},
        },
    )
    verify()


def verify():
    from fd9_checkpoint import verify as verify_old

    verify_old()
    m = read(OUT / "manifest.json")
    assert (
        m["scope"] == "user_closed_after_three_questions"
        and m["revised_three_question_scope_completed"]
        and not m["original_24_question_experiment_completed"]
    )
    assert all(
        (ROOT / p).resolve().is_relative_to(ROOT) and hashfile(ROOT / p) == h
        for p, h in m["files"].items()
    )
    stop = read(P / "three_case_stop.json")
    assert hashfile(P / "three_case_stop.json") == m["scope_sha256"]
    assert (
        hashfile(P / "plan.json") == stop["original_plan_sha256"]
        and hashfile(P / "asset_freeze.json") == stop["asset_freeze_sha256"]
    )
    assert all(
        hashfile(ROOT / "scripts" / n) == h
        for n, h in read(P / "plan.json")["frozen_code"].items()
    )
    assert (
        hashfile(ROOT / "scripts/fd9_qwen_three_score.py")
        == stop["scoped_grader_sha256"]
        and hashfile(ROOT / "scripts/fd9_qwen_score.py") == stop["frozen_grader_sha256"]
    )
    rows = lines(OUT / "new_task_results.jsonl")
    assert {(r["case"], r["arm"]) for r in rows} == {
        (c, a) for c in CASES for a in ARMS
    } and len(rows) == 12
    assert all(
        r["graded"]
        and r["sealed"]
        and r["run_sha256"] == stop["included_attempts"][r["run"]]
        and "final_answer_sha256" not in r
        for r in rows
    )
    groups = read(OUT / "comparison_summary.json")["groups"]
    for arm, g in groups.items():
        armrows = [r for r in rows if r["arm"] == arm]
        assert g["correct"] == sum(r["correct"] is True for r in armrows) and g[
            "wrong"
        ] == sum(r["correct"] is False for r in armrows)
        assert (
            g["unknown_among_graded"] == sum(r["correct"] is None for r in armrows)
            and g["planned"] == 3
        )
    pairs = lines(OUT / "paired_results.jsonl")
    assert len(pairs) == 15 and all(p["case"] in CASES for p in pairs)
    behaviors = lines(OUT / "behavior_comparison.jsonl")
    assert {
        (p["case"], p["left"], p["right"])
        for p in behaviors
        if p["comparison_scope"] == "prespecified"
    } == {(p["case"], p["left"], p["right"]) for p in pairs}
    assert {
        (p["case"], p["left"], p["right"])
        for p in behaviors
        if p["comparison_scope"] == "posthoc_document_lookup_only"
    } == {(c, "F", "N") for c in CASES}
    assert len(behaviors) == len(pairs) + len(CASES)
    states = lines(OUT / "validation_slots.jsonl")
    assert len(states) == 96 and Counter(r["state"] for r in states) == {
        "included_scored": 12,
        "excluded_preexisting_answer": 3,
        "interrupted_by_user": 1,
        "not_started": 80,
    }
    calls = lines(OUT / "calls.redacted.jsonl")
    assert len(calls) == len({r["id"] for r in calls}) and all(
        r["model"] == "qwen3-8b-local"
        and r["backend"] == "local_llama_cpp"
        and r["remote_requests"] == r["remote_api_cost"] == 0
        for r in calls
    )
    assert read(OUT / "cost_summary.json") == ledger(calls)
    audit = read(OUT / "branch_verification.json")
    assert (
        audit["reference_files_released"] == 3
        and audit["included_runs"] == 12
        and audit["validation_actor_requests_after_stop"] == 0
    )
    assert audit["totals"]["matching_native_tool_replies"] == len(
        lines(OUT / "tool_calls.redacted.jsonl")
    )
    assert (
        audit["source_runs_reverified"] == 90
        and audit["source_reviews_reverified"] == 13
        and audit["historical_paid_wires_reverified"] == 1658
        and not audit["owned_listeners_after_finish"]
    )
    assert read(OUT / "privacy_check.json")["private_text_matches"] == 0
    print(
        "Verified three independent questions, twelve grades, fifteen pairs, zero new remote requests,",
        len(m["files"]),
        "public files.",
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("build", "seal", "verify"))
    {"build": build, "seal": seal, "verify": verify}[cli.parse_args().action]()
