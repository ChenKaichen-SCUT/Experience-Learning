"""Frozen evaluation groups. All actors, parser, stopping and capacity handling come from ExpeL-0."""

from study import (
    BASE_OUT,
    DIAGNOSTIC,
    HERE,
    INDEPENDENT,
    OUT,
    REFERENCE,
    RUN,
    ensure_reference,
    filehash,
    jsonl,
    lines,
    packed,
    read,
    save,
    sha,
)
from games1 import worker_for
from learning1 import inputs, messages_for
from protocol1 import p1_messages
from capacity import repeat_episode
from evaluate import Actor, World
from learn import update
import upstream as off


def assemble(game, reset, arm, rules, q):
    actor = Actor(
        World(None), RUN, game, reset, arm, rules, q["selected_trajectory_contents"]
    )
    return off.wire(actor.collapse_prompts(actor.prompt_history))


def static_ids(g):
    return [f"static/{g['task_type']}/{i}" for i in range(2)]


def freeze_inputs():
    ensure_reference()
    plan, pool = inputs()
    state = []
    history = lines(OUT / "learning_trace_p1.jsonl")
    assert len(history) == len(plan) == 20
    for call, row in zip(plan, history, strict=True):
        assert call["call_id"] == row["call_id"] and packed(
            row["rules_before"]
        ) == packed(state)
        expected = p1_messages(messages_for(call, pool, state))
        assert expected == row["request"]["messages"]
        replay = update(row["raw_model_output"], state)
        assert packed(replay["rules_after"]) == packed(row["rules_after"])
        assert (
            row["response"]["choices"][0]["message"]["content"]
            == row["raw_model_output"]
        )
        state = row["rules_after"]
    assert state == read(OUT / "final_rules_p1.json")["rules"]
    assert read(OUT / "model_runtime.json") == read(BASE_OUT / "model_runtime.json")
    original = {
        r["query_task_id"]: r for r in lines(BASE_OUT / "retrieval_trace.jsonl")
    }
    known = read(BASE_OUT / "test_manifest.json")["games"]
    p0 = read(BASE_OUT / "final_rules.json")["rules"]
    resets = read(BASE_OUT / "test_resets.json")
    for arm, name in (
        ("E0", "no_learning"),
        ("E2", "insights_only"),
        ("E3", "full_expel"),
    ):
        for g, r in zip(known, lines(BASE_OUT / f"eval_{name}.jsonl"), strict=True):
            assert (
                g["task_id"] == r["task_id"]
                and sha(packed(r["initial"])) == resets[g["task_id"]]["reset_sha256"]
            )
            q = original[g["task_id"]]
            old = assemble(g, r["initial"], arm, p0, q)
            assert old == r["model_calls"][0]["request"]["messages"]
            if arm != "E0":
                new = assemble(g, r["initial"], arm, state, q)
                old_body = Actor.rule_template.format(
                    rules="\n".join(f"{i}. {t}" for i, (t, n) in enumerate(p0, 1))
                ).content
                new_body = Actor.rule_template.format(
                    rules="\n".join(f"{i}. {t}" for i, (t, n) in enumerate(state, 1))
                ).content
                assert (
                    old[0]["content"].count(old_body) == 1
                    and old[0]["content"].replace(old_body, new_body)
                    == new[0]["content"]
                )
    own = [
        "prompt_diff.patch",
        "parser_replay.jsonl",
        "learning_trace_p1.jsonl",
        "final_rules_p1.json",
        "model_runtime.json",
        "independent_manifest.json",
        "independent_resets.json",
        "independent_retrieval.jsonl",
        "retrieval_check.json",
    ]
    code = [
        "study.py",
        "protocol1.py",
        "learning1.py",
        "games1.py",
        "execute1.py",
        "design.json",
    ]
    receipts = dict(
        reference=REFERENCE,
        baseline_manifest_sha256=filehash(BASE_OUT / "release_manifest.json"),
        code={k: filehash(HERE / k) for k in code},
        files={k: filehash(OUT / k) for k in own},
        old_actor_initial_requests_reproduced=len(known) * 3,
        method_changes="only the rendered learner operation format; actor prompts differ only by the learned manual in P1",
    )
    target = OUT / "execution_freeze.json"
    if target.exists():
        assert read(target) == receipts, "Formal inputs changed"
    else:
        save(target, receipts)
    return sha(packed(receipts))


def cohort_data(kind):
    if kind == "diagnostic":
        games = read(BASE_OUT / "test_manifest.json")["games"]
        resets = read(BASE_OUT / "test_resets.json")
        q = lines(BASE_OUT / "retrieval_trace.jsonl")
    else:
        assert kind == "independent"
        games = read(OUT / "independent_manifest.json")["games"]
        resets = read(OUT / "independent_resets.json")
        q = lines(OUT / "independent_retrieval.jsonl")
    assert [x["query_task_id"] for x in q] == [g["task_id"] for g in games]
    return games, resets, {x["query_task_id"]: x for x in q}


def group_file(cohort, condition):
    if cohort == "diagnostic":
        return (
            OUT
            / {"E2-P1": "eval_insights_p1.jsonl", "E3-P1": "eval_full_p1.jsonl"}[
                condition
            ]
        )
    return OUT / "independent" / (condition + ".jsonl")


def run_group(cohort, condition, freeze_id):
    games, resets, queries = cohort_data(cohort)
    arm = condition.split("-")[0]
    v = "P1" if condition.endswith("-P1") else "P0"
    rules = read(
        OUT / "final_rules_p1.json" if v == "P1" else BASE_OUT / "final_rules.json"
    )["rules"]
    destination = group_file(cohort, condition)
    signature = sha(packed([freeze_id, cohort, condition, "main"]))
    if destination.exists():
        old = lines(destination)
        assert [r["task_id"] for r in old] == [g["task_id"] for g in games] and all(
            r["freeze_id"] == signature for r in old
        )
        return
    split = "valid_unseen" if cohort == "diagnostic" else "valid_seen"
    raw = []
    with worker_for(split, cohort + "-" + condition) as w:
        for i, g in enumerate(games, 1):
            tid = g["task_id"]
            q = queries[tid]
            row = repeat_episode(
                w,
                g,
                resets[tid],
                arm,
                rules,
                q,
                signature,
                RUN / "episodes" / cohort / condition,
            )
            assert row["selected_ids"] == (
                q["selected_trajectory_ids"] if arm == "E3" else static_ids(g)
            )
            raw.append(
                dict(
                    row,
                    condition=condition,
                    cohort=cohort,
                    rule_source=v if arm != "E0" else None,
                    retrieval_setting="main",
                )
            )
            if i % 10 == 0 or i == len(games):
                print(f"{cohort} {condition}: {i}/{len(games)}", flush=True)
    jsonl(destination, raw)


def sensitivity(freeze_id):
    games, resets, queries = cohort_data("diagnostic")
    baseline = read(BASE_OUT / "diagnostics/original_filter_comparison.json")
    p0 = {r["task_id"]: r for r in baseline["games"]}
    primary = {r["task_id"]: r for r in lines(group_file("diagnostic", "E3-P1"))}
    rules = read(OUT / "final_rules_p1.json")["rules"]
    docs = read(BASE_OUT / "retrieval_catalog.json")["docs"]
    contents = {r["shortest_id"]: r["task"] + "\n" + r["shortest"] for r in docs}
    fresh = []
    comparison = []
    signature = sha(packed([freeze_id, "diagnostic", "E3-P1", "official953"]))
    with worker_for("valid_unseen", "official-filter") as w:
        for g in games:
            tid = g["task_id"]
            q = queries[tid]
            old = primary[tid]
            ids = q["original_length_filter_selected"]
            query = dict(
                q,
                selected_trajectory_ids=ids,
                selected_trajectory_contents=[contents[i] for i in ids],
            )
            msgs = assemble(g, old["initial"], "E3", rules, query)
            initial_req = (old["model_calls"] or old["refused_requests"])[0]["request"]
            same = msgs == initial_req["messages"]
            assert (
                same
                == (
                    query["selected_trajectory_contents"]
                    == q["selected_trajectory_contents"]
                )
                == (ids == old["selected_ids"])
            )
            assert (
                sha(packed(old["initial"])) == resets[tid]["reset_sha256"]
                and initial_req["cache_prompt"] is False
            )
            assert ids == p0[tid]["filtered_ids"] and same == (
                not q["length_filter_changed"]
            )
            if same:
                actual = old
            else:
                actual = repeat_episode(
                    w,
                    g,
                    resets[tid],
                    "E3",
                    rules,
                    query,
                    signature,
                    RUN / "episodes" / "official953",
                )
                first = (actual["model_calls"] or actual["refused_requests"])[0][
                    "request"
                ]
                assert (
                    first == dict(initial_req, messages=msgs)
                    and actual["initial"] == old["initial"]
                )
                fresh.append(
                    dict(
                        actual,
                        condition="E3-P1",
                        cohort="diagnostic",
                        retrieval_setting="official953",
                    )
                )
            comparison.append(
                dict(
                    task_id=tid,
                    task_type=g["task_type"],
                    primary_ids=q["selected_trajectory_ids"],
                    filtered_ids=ids,
                    reused=same,
                    source="main: identical full first request, reset, ordered examples and frozen policy"
                    if same
                    else "fresh episode",
                    main_first_request_sha256=sha(packed(initial_req)),
                    filtered_first_request_sha256=sha(
                        packed(dict(initial_req, messages=msgs))
                    ),
                    p0_main_won=p0[tid]["primary_won"],
                    p1_main_won=old["success"],
                    p0_filtered_won=p0[tid]["filtered_won"],
                    p1_filtered_won=actual["success"],
                )
            )
    jsonl(OUT / "original_filter_p1_episodes.jsonl", fresh)
    save(
        OUT / "original_filter_comparison.json",
        dict(
            source_p0_sha256=filehash(
                BASE_OUT / "diagnostics/original_filter_comparison.json"
            ),
            source_main_p1_sha256=filehash(group_file("diagnostic", "E3-P1")),
            n=len(games),
            reused=len(games) - len(fresh),
            rerun=len(fresh),
            p0_wins=sum(r["p0_filtered_won"] for r in comparison),
            p1_wins=sum(r["p1_filtered_won"] for r in comparison),
            games=comparison,
        ),
    )


def evaluate_all():
    signature = freeze_inputs()
    for cohort, conditions in (
        ("diagnostic", DIAGNOSTIC),
        ("independent", INDEPENDENT),
    ):
        for condition in conditions:
            run_group(cohort, condition, signature)
    sensitivity(signature)
