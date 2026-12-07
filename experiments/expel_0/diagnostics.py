"""Post-baseline confirmations, kept outside the four main-arm result files."""

from expel_paths import ARMS, OUT, WORK, jsonl, lines, packed, read, save, sha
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
    recount_inputs()
