"""Game-level and visible-text-clustered paired analysis of the two frozen cohorts."""

import csv
import io
import math
from collections import Counter
import numpy as np
from study import BASE_OUT, OUT, PRIMARY_CONTRASTS, lines, read, save, sha, write
from learner_audit import audit_learning


def views(cohort):
    if cohort == "diagnostic":
        games = read(BASE_OUT / "test_manifest.json")["games"]
        files = {
            "E0": BASE_OUT / "eval_no_learning.jsonl",
            "E1": BASE_OUT / "eval_retrieve_only.jsonl",
            "E2-P0": BASE_OUT / "eval_insights_only.jsonl",
            "E3-P0": BASE_OUT / "eval_full_expel.jsonl",
            "E2-P1": OUT / "eval_insights_p1.jsonl",
            "E3-P1": OUT / "eval_full_p1.jsonl",
        }
    else:
        games = read(OUT / "independent_manifest.json")["games"]
        files = {
            a: OUT / "independent" / (a + ".jsonl")
            for a in ("E0", "E2-P0", "E2-P1", "E3-P0", "E3-P1")
        }
    data = {a: lines(p) for a, p in files.items()}
    ids = [g["task_id"] for g in games]
    for rows in data.values():
        assert [r["task_id"] for r in rows] == ids
        assert all(
            r["success"]
            == (
                r["trajectory"][-1]["environment"] if r["trajectory"] else r["initial"]
            )["won"]
            for r in rows
        )
    return games, data


def rng_design(games):
    keys = [g["official_task"] for g in games]
    ordered = list(dict.fromkeys(keys))
    idx = np.asarray([ordered.index(k) for k in keys], dtype=int)
    counts = np.bincount(idx)
    game_draw = np.random.default_rng(42).integers(len(keys), size=(10000, len(keys)))
    cluster_draw = np.random.default_rng(42).integers(
        len(ordered), size=(10000, len(ordered))
    )
    return idx, counts, game_draw, cluster_draw


def paired(games, new, old, design):
    delta = np.array(new, dtype=int) - np.array(old, dtype=int)
    idx, size, game_draw, cluster_draw = design
    cluster_total = np.bincount(idx, weights=delta)
    clustered = (
        100 * cluster_total[cluster_draw].sum(axis=1) / size[cluster_draw].sum(axis=1)
    )
    cases = {"gain": [], "loss": [], "both_fail": [], "both_win": []}
    for g, a, b in zip(games, new, old, strict=True):
        label = (
            "gain"
            if a and not b
            else "loss"
            if b and not a
            else "both_win"
            if a
            else "both_fail"
        )
        cases[label].append(g["task_id"])
    x, y = len(cases["gain"]), len(cases["loss"])
    p = min(
        1.0, 2 * sum(math.comb(x + y, k) for k in range(min(x, y) + 1)) / 2 ** (x + y)
    )
    return dict(
        n=len(games),
        new_wins=int(sum(new)),
        reference_wins=int(sum(old)),
        pp=float(100 * delta.mean()),
        paired_game_95_pp=np.percentile(
            100 * delta[game_draw].mean(axis=1), [2.5, 97.5]
        ).tolist(),
        paired_cluster_95_pp=np.percentile(clustered, [2.5, 97.5]).tolist(),
        exact_mcnemar_two_sided=p,
        counts={k: len(v) for k, v in cases.items()},
        task_ids=cases,
        distinct_visible_clusters=len(size),
    )


def costs(rows):
    def subgroup(v):
        measures = ("env_steps", "calls", "input_tokens", "output_tokens", "seconds")
        return {
            "n": len(v),
            **{
                k: dict(
                    total=sum(r[k] for r in v),
                    mean=sum(r[k] for r in v) / len(v) if v else None,
                )
                for k in measures
            },
        }

    caps = []
    for r in rows:
        if r["termination_reason"] == "native_context_exhausted":
            e = r["native_capacity_receipt"]
            caps.append(
                dict(
                    task_id=r["task_id"],
                    env_steps=r["env_steps"],
                    request_sha256=e["request_sha256"],
                    serialized_input_tokens=e["input_tokens"],
                    response_usage=(e["response"] or {}).get("usage"),
                )
            )
    successes = sum(r["success"] for r in rows)
    return dict(
        scheduled=len(rows),
        executed=len(rows),
        successes=successes,
        success_rate=successes / len(rows),
        failures=len(rows) - successes,
        all=subgroup(rows),
        success_only=subgroup([r for r in rows if r["success"]]),
        endings=Counter(r["termination_reason"] for r in rows),
        two_bare_look_stops=[
            r["task_id"]
            for r in rows
            if r["termination_reason"] == "repeated_action"
            and r["trajectory"][-1]["dispatched"] == "look"
        ],
        native_capacity_events=caps,
        unfinished_infrastructure_cases=0,
    )


def contrast_name(new, ref):
    return new + " minus " + ref


def initial_context_change(p1, p0):
    def prompt_size(episode):
        if episode["model_calls"]:
            return episode["model_calls"][0]["response"]["usage"]["prompt_tokens"]
        return episode["refused_requests"][0]["receipt"]["input_tokens"]

    deltas = [
        prompt_size(new) - prompt_size(old) for new, old in zip(p1, p0, strict=True)
    ]
    return dict(
        minimum=min(deltas),
        maximum=max(deltas),
        mean=sum(deltas) / len(deltas),
        number_of_game_pairs=len(deltas),
        difference_counts=Counter(deltas),
    )


def analyze():
    learning = audit_learning()
    metrics = dict(
        complete=True,
        baseline_commit="214db5b7f7a2d014bb9da1df25ef45ef62d142d5",
        learning={
            v: dict(
                all=learning[v]["all"],
                compare=learning[v]["compare"],
                success=learning[v]["success"],
                final={
                    k: value
                    for k, value in learning[v]["final"].items()
                    if k != "history"
                },
            )
            for v in ("P0", "P1")
        },
        resampling=dict(
            seed=42,
            replicates=10000,
            cluster_weight="pool games in sampled visible-text clusters",
            interval="paired percentile",
        ),
        cohorts={},
    )
    table = []
    by_type = []
    for cohort in ("diagnostic", "independent"):
        games, data = views(cohort)
        design = rng_design(games)
        scores = {a: [r["success"] for r in rows] for a, rows in data.items()}
        contrasts = {
            contrast_name(a, b): paired(games, scores[a], scores[b], design)
            for a, b in PRIMARY_CONTRASTS
        }
        for a in ("E2-P0", "E3-P0"):
            contrasts[contrast_name(a, "E0")] = paired(
                games, scores[a], scores["E0"], design
            )
        negative = {}
        ids = [g["task_id"] for g in games]
        for arm in ("E2", "E3"):
            old = set(contrasts[contrast_name(arm + "-P0", "E0")]["task_ids"]["loss"])
            new = set(contrasts[contrast_name(arm + "-P1", "E0")]["task_ids"]["loss"])
            negative[arm] = dict(
                p0=len(old),
                p1=len(new),
                recovered=[t for t in ids if t in old - new],
                introduced=[t for t in ids if t in new - old],
                persistent=[t for t in ids if t in old & new],
            )
        metrics["cohorts"][cohort] = dict(
            games=len(games),
            visible_clusters=len(design[1]),
            largest_cluster=int(max(design[1])),
            groups={a: costs(v) for a, v in data.items()},
            contrasts=contrasts,
            negative_transfer_relative_to_E0=negative,
            initial_prompt_token_change={
                a: initial_context_change(data[a + "-P1"], data[a + "-P0"])
                for a in ("E2", "E3")
            },
        )
        for i, g in enumerate(games):
            row = dict(
                cohort=cohort,
                split="valid_unseen" if cohort == "diagnostic" else "valid_seen",
                task_id=g["task_id"],
                game_id=g["game_id"],
                task_type=g["task_type"],
                visible_text_sha256=sha(g["official_task"].encode()),
            )
            for a in ("E0", "E1", "E2-P0", "E2-P1", "E3-P0", "E3-P1"):
                for col in (
                    "success",
                    "termination_reason",
                    "env_steps",
                    "calls",
                    "input_tokens",
                    "output_tokens",
                    "seconds",
                ):
                    row[a + "_" + col] = data[a][i][col] if a in data else None
            for k, v in contrasts.items():
                row[k] = next(
                    label
                    for label, group in v["task_ids"].items()
                    if g["task_id"] in group
                )
            table.append(row)
        for t in sorted({g["task_type"] for g in games}):
            mask = [i for i, g in enumerate(games) if g["task_type"] == t]
            by_type.append(
                dict(
                    cohort=cohort,
                    task_type=t,
                    n=len(mask),
                    **{
                        a: sum(scores[a][i] for i in mask) if a in scores else None
                        for a in ("E0", "E1", "E2-P0", "E2-P1", "E3-P0", "E3-P1")
                    },
                )
            )
        if cohort == "diagnostic":
            sensitivity = read(OUT / "original_filter_comparison.json")
            rows = sensitivity["games"]
            assert [r["task_id"] for r in rows] == ids
            metrics["original_filter"] = dict(
                rerun=sensitivity["rerun"],
                reused=sensitivity["reused"],
                p1_minus_p0=paired(
                    games,
                    [r["p1_filtered_won"] for r in rows],
                    [r["p0_filtered_won"] for r in rows],
                    design,
                ),
                filtered_p1_minus_unfiltered_p1=paired(
                    games,
                    [r["p1_filtered_won"] for r in rows],
                    [r["p1_main_won"] for r in rows],
                    design,
                ),
            )
    for name, rows in (
        ("task_comparison.csv", table),
        ("metrics_by_task_type.csv", by_type),
    ):
        buf = io.StringIO(newline="")
        w = csv.DictWriter(buf, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
        write(OUT / name, buf.getvalue().encode())
    save(OUT / "metrics_summary.json", metrics)
    return metrics
