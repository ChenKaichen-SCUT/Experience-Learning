"""Join actual learning, recall, prompts and environment outcomes after evaluation."""

from collections import Counter, defaultdict
from expel_paths import ARMS, OUT, lines, packed, read, save, sha


def audit():
    metrics = read(OUT / "metrics_summary.json")
    assert metrics["complete"]
    trace = lines(OUT / "learning_trace.jsonl")
    pool = lines(OUT / "experience_pool.jsonl")
    catalog = read(OUT / "retrieval_catalog.json")["docs"]
    queries = {r["query_task_id"]: r for r in lines(OUT / "retrieval_trace.jsonl")}
    rules = read(OUT / "final_rules.json")["rules"]
    exposures, actual = Counter(), Counter()
    for q in queries.values():
        exposures.update(q["selected_trajectory_ids"])
    for r in trace:
        actual.update(r["trajectory_ids"])
    source = {}
    for t in pool:
        tid = t["trajectory_id"]
        source[tid] = dict(
            game=t["game_alias"],
            won=t["success"],
            learning_calls=t["learning_calls"],
            searchable=t["retrieval_candidate"],
            selected_games=exposures[tid],
        )
        assert actual[tid] == len(t["learning_calls"])
    history = []
    for i, (text, votes) in enumerate(rules, 1):
        edits = []
        for r in trace:
            for event in r["changes"]:
                if any(x and x[0] == text for x in (event["before"], event["after"])):
                    edits.append(
                        dict(
                            call_id=r["call_id"],
                            trajectory_ids=r["trajectory_ids"],
                            **event,
                        )
                    )
        history.append(dict(number=i, text=text, votes=votes, history=edits))
    group_stats = {}
    for group in ("compare", "success"):
        rows = [r for r in trace if r["stage"] == group]
        group_stats[group] = dict(
            calls=len(rows),
            parsed=Counter(
                op.split()[0] for r in rows for op, t in r["parsed_operations"]
            ),
            rejected=Counter(
                x["stage"] for r in rows for x in r["rejected_operations"]
            ),
            zero_parsed=[r["call_id"] for r in rows if not r["parsed_operations"]],
            state_unchanged=[
                r["call_id"] for r in rows if r["rules_before"] == r["rules_after"]
            ],
            updater_exception=[r["call_id"] for r in rows if r["update_exception"]],
        )
    actor = {}
    paired = {}
    index_by_id = {d["shortest_id"]: d for d in catalog}
    for arm, name in ARMS.items():
        rows = lines(OUT / f"eval_{name}.jsonl")
        stop = defaultdict(list)
        for r in rows:
            tid = r["task_id"]
            steps = r["trajectory"]
            last = (
                steps[-1]
                if steps
                else {"repeated_official_action": False, "environment": r["initial"]}
            )
            stop[r["termination_reason"]].append(tid)
            if (
                last["repeated_official_action"]
                and not r["success"]
                and last["environment"]["observation"].strip() == "Nothing happens."
            ):
                stop["terminated_on_repeated_rejection"].append(tid)
            if any(s["official_action"] == "N/A" for s in steps):
                stop["at_least_one_NA"].append(tid)
            if (
                r["termination_reason"] == "repeated_action"
                and steps[-1]["dispatched"] == "look"
            ):
                assert steps[-2]["dispatched"] == "look"
                stop["terminal_consecutive_bare_look"].append(tid)
            if any(s["official_action"] != s["dispatched"] for s in steps):
                stop["uses_put_alias"].append(tid)
            if not r["success"] and any(
                s["environment"]["observation"].startswith("You pick up") for s in steps
            ):
                stop["picked_something_then_failed"].append(tid)
            paired.setdefault(tid, {})[arm] = dict(
                success=r["success"],
                type=r["task_type"],
                ending=r["termination_reason"],
                steps=r["env_steps"],
                commands=[s["dispatched"] for s in steps],
                final_feedback=last["environment"]["observation"],
                selected_ids=r["selected_ids"],
                first_messages_sha256=sha(
                    packed(
                        (r["model_calls"] or r["refused_requests"])[0]["request"][
                            "messages"
                        ]
                    )
                ),
            )
        actor[arm] = dict(n=len(rows), task_ids=dict(stop))
    retrieval_family = defaultdict(lambda: Counter())
    dynamic = []
    for tid, q in queries.items():
        qids = q["selected_trajectory_ids"]
        n = sum(not t.startswith("static/") for t in qids)
        family = paired[tid]["E0"]["type"]
        retrieval_family[family][f"alf1_examples_{n}"] += 1
        if n:
            dynamic.append(tid)
        assert all(i in index_by_id for i in qids)
    cases = {}
    contexts = defaultdict(list)
    for tid, g in paired.items():
        commands = [g[a]["commands"] for a in ("E0", "E3")]
        prefix = 0
        for left, right in zip(*commands):
            if left != right:
                break
            prefix += 1
        cases[tid] = dict(
            arms=g,
            common_action_prefix_E0_E3=prefix,
            first_distinct_actions={
                a: (
                    g[a]["commands"][prefix] if prefix < len(g[a]["commands"]) else None
                )
                for a in ("E0", "E3")
            },
        )
        for left, right in (("E0", "E1"), ("E2", "E3")):
            same = g[left]["first_messages_sha256"] == g[right]["first_messages_sha256"]
            if same:
                contexts[left + "_" + right].append(
                    dict(
                        task_id=tid,
                        same_commands=g[left]["commands"] == g[right]["commands"],
                        same_outcome=g[left]["success"] == g[right]["success"],
                    )
                )
    result = dict(
        rule_history=history,
        learning_stages=group_stats,
        source_utilization=source,
        distinct_sources_in_extraction=len(actual),
        distinct_alf1_sources_selected=len(
            [t for t in exposures if not t.startswith("static/")]
        ),
        retrieval_by_family=dict(retrieval_family),
        queries_with_alf1=dynamic,
        identical_prompt_controls=dict(contexts),
        actor=actor,
        cases=cases,
    )
    filtered_path = OUT / "diagnostics/original_filter_comparison.json"
    if filtered_path.exists():
        from math import comb
        import numpy as np

        filtered = read(filtered_path)["games"]
        comparisons = {}
        draw = np.random.default_rng(42).integers(
            len(filtered), size=(10000, len(filtered))
        )
        for label in ("E0", "E3"):
            difference = np.array(
                [
                    int(r["filtered_won"]) - int(paired[r["task_id"]][label]["success"])
                    for r in filtered
                ]
            )
            gain, loss = int(sum(difference == 1)), int(sum(difference == -1))
            comparisons[label] = dict(
                gain=gain,
                loss=loss,
                pp=100 * difference.mean(),
                paired_bootstrap_95_pp=np.percentile(
                    100 * difference[draw].mean(axis=1), [2.5, 97.5]
                ).tolist(),
                exact_mcnemar_two_sided=min(
                    1,
                    2
                    * sum(comb(gain + loss, k) for k in range(min(gain, loss) + 1))
                    / 2 ** (gain + loss),
                ),
            )
        result["original_filter_vs_primary_arm"] = comparisons
    result["distinct_visible_initial_queries"] = len(
        {q["query_text"] for q in queries.values()}
    )
    save(OUT / "investigation_evidence.json", result)
    return result
