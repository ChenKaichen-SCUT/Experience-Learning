"""Paired game-level statistics. No expression below is sent to the actors."""

import csv
from collections import Counter
import io
import math
import os
from statistics import mean

from expel_paths import ARMS, OUT, SEED, WORK, lines, read, save, write

CONTRASTS = {
    "full_minus_base": [-1, 0, 0, 1],
    "retrieve_minus_base": [-1, 1, 0, 0],
    "insights_minus_base": [-1, 0, 1, 0],
    "rules_with_retrieval": [0, -1, 0, 1],
    "retrieval_with_rules": [0, 0, -1, 1],
    "interaction": [1, -1, -1, 1],
}
CELLS = {
    (False, True): "gain",
    (True, False): "loss",
    (False, False): "both_fail",
    (True, True): "both_win",
}


def csv_out(path, rows):
    buf = io.StringIO(newline="")
    csv_writer = csv.DictWriter(buf, list(rows[0]), lineterminator="\n")
    csv_writer.writeheader()
    csv_writer.writerows(rows)
    write(path, buf.getvalue().encode())


def measures(rows):
    scores = {}
    for col in ("env_steps", "calls", "input_tokens", "output_tokens", "seconds"):
        values = [r[col] for r in rows]
        scores["mean_" + col] = mean(values) if rows else None
        scores["sum_" + col] = sum(values)
    return dict(n=len(rows), **scores)


def metrics(rows, n):
    wins = [r for r in rows if r["success"]]
    return dict(
        scheduled=n,
        executed=len(rows),
        exceptions=n - len(rows),
        successes=len(wins),
        failures=len(rows) - len(wins),
        success_rate=len(wins) / n,
        all_executed=measures(rows),
        successful=measures(wins),
        endings=Counter(r["termination_reason"] for r in rows),
    )


def analyze():
    import numpy as np
    import tiktoken

    os.environ["TIKTOKEN_CACHE_DIR"] = str(WORK / "tokenizer-cache")
    tokenizer = tiktoken.encoding_for_model("gpt-3.5-turbo")
    games = read(OUT / "test_manifest.json")["games"]
    ids = [g["task_id"] for g in games]
    if any(not (OUT / f"eval_{name}.jsonl").exists() for name in ARMS.values()):
        partial = {}
        for arm in ARMS:
            completed, interrupted, pending = [], [], []
            for task in ids:
                folder = WORK / "evaluation" / arm / task
                if (folder / "result.json").exists():
                    completed.append(read(folder / "result.json"))
                elif folder.exists():
                    interrupted.append(
                        dict(
                            task_id=task,
                            errors=[
                                read(p) for p in folder.glob("call-*/error-*.json")
                            ],
                        )
                    )
                else:
                    pending.append(task)
            known_faults = sum(bool(r["errors"]) for r in interrupted)
            partial[arm] = dict(
                scheduled=len(ids),
                executed=len(completed),
                confirmed_successes=sum(r["success"] for r in completed),
                confirmed_failures=sum(not r["success"] for r in completed),
                infrastructure_errors=known_faults,
                interrupted_or_in_flight=interrupted,
                pending=pending,
            )
        save(OUT / "metrics_summary.json", dict(complete=False, per_arm=partial))
        return
    results, summary, types = {}, {}, []
    usage_audit = {}
    for arm, name in ARMS.items():
        rows = lines(OUT / f"eval_{name}.jsonl")
        assert [r["task_id"] for r in rows] == ids
        assert all(
            r["success"]
            == (
                r["trajectory"][-1]["environment"] if r["trajectory"] else r["initial"]
            )["won"]
            for r in rows
        )
        results[arm] = {r["task_id"]: r for r in rows}
        summary[arm] = metrics(rows, len(ids))
        gpt_counts = []
        native_counts = []
        first_cached = []
        for row in rows:
            for i, c in enumerate(row["model_calls"]):
                native_counts.append(c["response"]["usage"]["total_tokens"])
                gpt_counts.append(
                    len(
                        tokenizer.encode(
                            c["request"]["messages"][0]["content"],
                            disallowed_special=(),
                        )
                    )
                )
                if i == 0:
                    first_cached.append(
                        c["response"]["usage"]["prompt_tokens_details"]["cached_tokens"]
                    )
        usage_audit[arm] = dict(
            max_counterfactual_gpt_prompt=max(gpt_counts),
            over_official_15800=sum(x > 15800 for x in gpt_counts),
            max_native_input_plus_output=max(native_counts),
            max_cached_on_first_call=max(first_cached),
        )
        calls = [c for r in rows for c in r["model_calls"]]
        reported_reasoning = [
            details["reasoning_tokens"]
            for c in calls
            for details in [
                c["response"]["usage"].get("completion_tokens_details") or {}
            ]
            if details.get("reasoning_tokens") is not None
        ]
        usage_audit[arm].update(
            finish_reasons=Counter(
                c["response"]["choices"][0]["finish_reason"] for c in calls
            ),
            reasoning_tokens_sum=sum(reported_reasoning)
            if reported_reasoning
            else None,
            responses_with_reported_reasoning_tokens=len(reported_reasoning),
            responses_with_separate_reasoning_text=sum(
                bool(c["response"]["choices"][0]["message"].get("reasoning_content"))
                for c in calls
            ),
            native_capacity_events=[
                dict(
                    task_id=r["task_id"],
                    env_steps=r["env_steps"],
                    input_tokens=r["native_capacity_receipt"]["input_tokens"],
                    response_usage=(r["native_capacity_receipt"]["response"] or {}).get(
                        "usage"
                    ),
                    request_sha256=r["native_capacity_receipt"]["request_sha256"],
                )
                for r in rows
                if "native_capacity_receipt" in r
            ],
        )
        speeds = [
            c["response"]["timings"]["predicted_per_second"]
            for c in calls
            if c["response"]["timings"]["predicted_n"] > 0
        ]
        summary[arm]["recorded_cost"] = {
            "model_http_seconds": sum(c["seconds"] for c in calls),
            "llama_prefill_seconds": sum(
                c["response"]["timings"]["prompt_ms"] for c in calls
            )
            / 1000,
            "llama_decode_seconds": sum(
                c["response"]["timings"]["predicted_ms"] for c in calls
            )
            / 1000,
            "known_environment_step_seconds": sum(
                st["environment_seconds"]
                for r in rows
                for st in r["trajectory"]
                if st["environment_seconds"] is not None
            ),
            "unavailable_environment_step_timings": sum(
                st["environment_seconds"] is None
                for r in rows
                for st in r["trajectory"]
            ),
            "attempted_requests": sum(
                r.get("attempted_model_requests", r["calls"]) for r in rows
            ),
            "cached_input_tokens": sum(
                c["response"]["usage"]["prompt_tokens_details"]["cached_tokens"]
                for c in calls
            ),
            "first_response_unix_second": min(c["response"]["created"] for c in calls),
            "last_response_unix_second": max(c["response"]["created"] for c in calls),
            "decode_tokens_per_second_p10_p50_p90": np.percentile(
                speeds, [10, 50, 90]
            ).tolist(),
        }
        for family in sorted({g["task_type"] for g in games}):
            m = metrics(
                [r for r in rows if r["task_type"] == family],
                sum(g["task_type"] == family for g in games),
            )
            types.append(
                dict(
                    arm=arm,
                    task_type=family,
                    scheduled=m["scheduled"],
                    executed=m["executed"],
                    successes=m["successes"],
                    failures=m["failures"],
                    success_rate=m["success_rate"],
                    **{
                        "all_" + k: v
                        for k, v in m["all_executed"].items()
                        if k.startswith("mean_")
                    },
                    **{
                        "successful_" + k: v
                        for k, v in m["successful"].items()
                        if k.startswith("mean_")
                    },
                )
            )
    csv_out(OUT / "metrics_by_task_type.csv", types)
    paired = {k: [] for k in CELLS.values()}
    comparisons = []
    for g in games:
        tid = g["task_id"]
        arms = {a: results[a][tid] for a in ARMS}
        key = CELLS[arms["E0"]["success"], arms["E3"]["success"]]
        paired[key].append(tid)
        base = dict(
            task_id=tid,
            game_id=g["game_id"],
            task_type=g["task_type"],
            paired_outcome=key,
        )
        for a, r in arms.items():
            for col in (
                "success",
                "env_steps",
                "calls",
                "termination_reason",
                "input_tokens",
                "output_tokens",
                "seconds",
            ):
                base[a + "_" + col] = r[col]
        comparisons.append(base)
    csv_out(OUT / "task_comparison.csv", comparisons)
    y = np.asarray([[int(results[a][i]["success"]) for a in ARMS] for i in ids])
    rng = np.random.default_rng(SEED)
    draw = rng.integers(0, len(ids), size=(10000, len(ids)))
    diffs = {}
    for name, weights in CONTRASTS.items():
        paired_delta = y @ weights
        ci = np.percentile(100 * paired_delta[draw].mean(axis=1), [2.5, 97.5])
        diffs[name] = dict(
            pp=float(100 * paired_delta.mean()), paired_bootstrap_95_pp=ci.tolist()
        )
    b, c = len(paired["gain"]), len(paired["loss"])
    p = min(
        1, 2 * sum(math.comb(b + c, j) for j in range(min(b, c) + 1)) / 2 ** (b + c)
    )
    learning = lines(OUT / "learning_trace.jsonl")
    retrieval = lines(OUT / "retrieval_trace.jsonl")
    matrix = Counter(
        "".join(str(int(results[a][i]["success"])) for a in ARMS) for i in ids
    )
    save(
        OUT / "metrics_summary.json",
        dict(
            complete=True,
            unit="game instance",
            per_arm=summary,
            outcome_patterns_E0_E1_E2_E3=matrix,
            contrasts=diffs,
            paired_task_ids=paired,
            mcnemar_exact_two_sided=dict(gain=b, loss=c, p=p),
            bootstrap=dict(seed=SEED, replicates=10000, method="paired percentile"),
            inference_token_audit=usage_audit,
            learning=dict(
                calls=len(learning),
                input_tokens=sum(r["usage"]["prompt_tokens"] for r in learning),
                output_tokens=sum(r["usage"]["completion_tokens"] for r in learning),
                seconds=sum(r["seconds"] for r in learning),
                maximum_input=max(r["usage"]["prompt_tokens"] for r in learning),
            ),
            retrieval=dict(
                queries=len(retrieval),
                seconds=sum(r["retrieval_time"] for r in retrieval),
                embedding_query_tokens=sum(r["retrieval_tokens"] for r in retrieval),
                length_filter_changed=sum(
                    r["length_filter_changed"] for r in retrieval
                ),
                selections=Counter(
                    t for r in retrieval for t in r["selected_trajectory_ids"]
                ),
            ),
            timing_scope="Per-task reset, model HTTP, environment and checkpoints; shared startup/indexing/learning separate.",
        ),
    )
