"""Post-baseline confirmations, kept outside the four main-arm result files."""

from expel_paths import ARMS, OUT, WORK, filehash, jsonl, lines, packed, read, save, sha
from environment import UnseenWorker
from evaluate import freeze
from capacity import repeat_episode
from learn import update
from model import generate, post
import upstream as off


def recount_inputs():
    """Independently tokenize the saved, fully rendered requests without generating."""
    cache, results = {}, {}
    for name in ("learning", *ARMS):
        calls = (
            [(r["call_id"], r) for r in lines(OUT / "learning_trace.jsonl")]
            if name == "learning"
            else [
                (f"{r['task_id']}/{i}", c)
                for r in lines(OUT / f"eval_{ARMS[name]}.jsonl")
                for i, c in enumerate(r["model_calls"], 1)
            ]
        )
        largest, mismatches = 0, []
        for ident, row in calls:
            request = row["request"]
            key = sha(packed([request["messages"], request["chat_template_kwargs"]]))
            if key not in cache:
                cache[key] = post("/v1/chat/completions/input_tokens", request)[
                    "input_tokens"
                ]
            count = cache[key]
            largest = max(largest, count)
            billed = row["response"]["usage"]["prompt_tokens"]
            if count != billed:
                mismatches.append(
                    dict(
                        id=ident,
                        serialized_input_tokens=count,
                        receipt_input_tokens=billed,
                    )
                )
        results[name] = dict(
            calls=len(calls), largest_input=largest, mismatches=mismatches
        )
    save(
        OUT / "diagnostics/token_recount.json",
        dict(groups=results, distinct_inputs=len(cache), model_generations=0),
    )


def check_original_filter(games, resets, rules, queries, original, signature):
    catalog = read(OUT / "retrieval_catalog.json")
    examples = {
        d["shortest_id"]: d["task"] + "\n" + d["shortest"] for d in catalog["docs"]
    }
    reruns = []
    rows = []
    with UnseenWorker("official-length-filter") as worker:
        for tid, game in games.items():
            q = queries[tid]
            filtered = q["original_length_filter_selected"]
            baseline = original[tid]
            changed = filtered != baseline["selected_ids"]
            assert changed == q["length_filter_changed"]
            if changed:
                query = dict(
                    q,
                    selected_trajectory_ids=filtered,
                    selected_trajectory_contents=[examples[i] for i in filtered],
                )
                row = repeat_episode(
                    worker,
                    game,
                    resets[tid],
                    "E3",
                    rules,
                    query,
                    signature,
                    WORK / "diagnostics/original-length-filter",
                )
                assert (
                    row["selected_ids"] == filtered
                    and row["initial"] == baseline["initial"]
                )
                reruns.append(row)
            else:
                row = baseline
            rows.append(
                dict(
                    task_id=tid,
                    task_type=game["task_type"],
                    rerun=changed,
                    primary_won=baseline["success"],
                    filtered_won=row["success"],
                    primary_ids=baseline["selected_ids"],
                    filtered_ids=filtered,
                )
            )
    jsonl(OUT / "diagnostics/original_filter_episodes.jsonl", reruns)
    save(
        OUT / "diagnostics/original_filter_comparison.json",
        dict(
            reference="Frozen E3, same greedy model, manual, test order, resets and backend; only the official candidate length filter changes.",
            maximum_gpt_fewshot_tokens=catalog["max_fewshot_tokens_auto"],
            no_change_source="Unchanged ordered examples reuse the original E3 record.",
            frozen_e3_sha256=filehash(OUT / "eval_full_expel.jsonl"),
            n=len(rows),
            reruns=len(reruns),
            reused=len(rows) - len(reruns),
            primary_wins=sum(r["primary_won"] for r in rows),
            filtered_wins=sum(r["filtered_won"] for r in rows),
            gains=[
                r["task_id"] for r in rows if not r["primary_won"] and r["filtered_won"]
            ],
            losses=[
                r["task_id"] for r in rows if r["primary_won"] and not r["filtered_won"]
            ],
            games=rows,
        ),
    )


def diagnose():
    metrics = read(OUT / "metrics_summary.json")
    assert metrics["complete"] and all(
        v["exceptions"] == 0 for v in metrics["per_arm"].values()
    )
    games = {g["task_id"]: g for g in read(OUT / "test_manifest.json")["games"]}
    resets = read(OUT / "test_resets.json")
    rules = read(OUT / "final_rules.json")["rules"]
    queries = {q["query_task_id"]: q for q in lines(OUT / "retrieval_trace.jsonl")}
    primary = {
        a: {r["task_id"]: r for r in lines(OUT / f"eval_{ARMS[a]}.jsonl")}
        for a in ("E0", "E3")
    }
    selected = [
        (key, metrics["paired_task_ids"][key][0])
        for key in ("gain", "loss", "both_fail")
        if metrics["paired_task_ids"][key]
    ]
    signature = freeze()
    raw, comparisons = [], []
    with UnseenWorker("confirm") as worker:
        for key, tid in selected:
            for arm in ("E0", "E3"):
                row = repeat_episode(
                    worker,
                    games[tid],
                    resets[tid],
                    arm,
                    rules,
                    queries[tid],
                    signature,
                    WORK / "diagnostics/repeat",
                )
                orig = primary[arm][tid]

                def actions(r):
                    return [s["dispatched"] for s in r["trajectory"]]

                raw.append(row)
                comparisons.append(
                    dict(
                        task_id=tid,
                        arm=arm,
                        selection=key,
                        original_win=orig["success"],
                        repeated_win=row["success"],
                        same_actions=actions(row) == actions(orig),
                        same_parsed_messages=[
                            c["parsed_message"] for c in row["model_calls"]
                        ]
                        == [c["parsed_message"] for c in orig["model_calls"]],
                        first_request_identical=orig["model_calls"][0]["request"]
                        == row["model_calls"][0]["request"],
                    )
                )
    jsonl(OUT / "diagnostics/episode_repeats.jsonl", raw)
    pool = lines(OUT / "experience_pool.jsonl")
    by_id = {r["trajectory_id"]: r for r in pool}
    first = {}
    for r in pool:
        if r["success"]:
            first.setdefault(r["game_id"], r["trajectory_id"])
    history = lines(OUT / "learning_trace.jsonl")
    last_compare = [r for r in history if r["stage"] == "compare"][-1]
    state, trace = last_compare["rules_after"], []
    for i, ids in enumerate(
        off.success_batches(
            list(first.values()), len({r["game_id"] for r in pool}), 43
        ),
        1,
    ):
        successes = "\n\n".join(
            by_id[t]["task_description"] + "\n" + by_id[t]["trajectory_text"]
            for t in ids
        )
        messages = off.critique_prompt(successes.strip(), None, None, state)
        path = WORK / "diagnostics/learning-seed-43" / str(i)
        receipt = generate(path, messages)
        output = receipt["response"]["choices"][0]["message"]["content"]
        item = dict(
            trajectory_ids=ids,
            rules_before=state,
            messages=messages,
            request=read(path / "request.json"),
            raw_model_output=output,
            **receipt,
            **update(output, state),
        )
        trace.append(item)
        state = item["rules_after"]
    jsonl(OUT / "diagnostics/learning_seed_43.jsonl", trace)
    exact = {r[0] for r in state} & {r[0] for r in rules}
    save(
        OUT / "diagnostics/summary.json",
        dict(
            selection="first manifest ID in each nonempty gain/loss/both_fail cell",
            repeats=comparisons,
            alternate_seed=43,
            shared_compare_checkpoint=last_compare["call_id"],
            shared_compare_sha256=sha(packed(last_compare["rules_after"])),
            alternate_rules=state,
            original_rule_count=len(rules),
            exact_text_overlap=len(exact),
            common_rule_texts=sorted(exact),
            alternate_rules_evaluated_on_holdout=False,
        ),
    )
    check_original_filter(games, resets, rules, queries, primary["E3"], signature)
    recount_inputs()
