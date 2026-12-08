"""Join receipts to all logical cells and retain the target/source/slot levels of replication."""

from collections import Counter, defaultdict
from statistics import mean

from common2 import (
    COHORTS,
    OUT,
    RESOURCES,
    ROOT,
    lines,
    read,
    read_gzip,
    save,
    write_csv,
)
from contrasts2 import binary_label, comparisons, paired_comparisons


def grouped(rows, keys):
    groups = defaultdict(list)
    for r in rows:
        groups[tuple(r[k] for k in keys)].append(r)
    return groups


def summary(rows):
    counts = Counter(r["outcome_pair"] for r in rows)
    return dict(
        uses=len(rows),
        targets=len({r["target_task_id"] for r in rows}),
        positive=counts["gain"],
        negative=counts["loss"],
        both_win=counts["both_win"],
        both_fail=counts["both_fail"],
        net=counts["gain"] - counts["loss"],
        mean_step_delta=mean(r["step_delta"] for r in rows) if rows else None,
        mean_input_token_delta=mean(r["input_token_delta"] for r in rows)
        if rows
        else None,
        mean_output_token_delta=mean(r["output_token_delta"] for r in rows)
        if rows
        else None,
    )


def make_matrix(plan, episodes, src_labels, compat):
    out = []
    for cell in plan["matrix"]:
        h, tid = cell["source_trajectory_id"], cell["target_task_id"]
        meta = plan["example_metadata"][h]
        a, b = episodes[cell["intervention"]], episodes[cell["baseline"]]
        x, y = int(a["success"]), int(b["success"])
        out.append(
            dict(
                target_task_id=tid,
                target_game_id=a["target_game_id"],
                target_cohort=cell["target_cohort"],
                split=COHORTS[cell["target_cohort"]],
                source_game_id=meta["source_game_id"],
                source_game_alias=meta["source_game_alias"],
                source_trajectory_id=h,
                original_shortest_attempt=int(h == meta["shortest_id"]),
                example_position=cell["example_position"],
                companion_example_id=cell["companion_example_id"],
                embedding_distance=cell["embedding_distance"],
                embedding_rank=cell["embedding_rank"],
                original_document_rank=cell["original_document_rank"],
                equally_distant_history_documents=cell[
                    "equally_distant_history_documents"
                ],
                baseline_success=y,
                intervention_success=x,
                transfer_delta=x - y,
                outcome_pair=binary_label(x, y),
                baseline_termination=b["termination_reason"],
                intervention_termination=a["termination_reason"],
                trajectory_tokens=meta["trajectory_tokens"],
                rendered_example_tokens=meta["rendered_tokens"],
                source_env_steps=meta["env_steps"],
                source_successes=meta["source_successes"],
                repeated_actions=meta["repeated_action_occurrences"],
                adjacent_repeats=meta["adjacent_repeats"],
                no_effect_feedback=meta["no_effect_feedback"],
                source_text_sha256=meta["rendered_sha256"],
                **src_labels[h],
                **compat[tid, h],
                env_steps=a["env_steps"],
                model_calls=a["calls"],
                model_requests_attempted=a["requests_attempted"],
                refused_input_tokens=a["refused_input_tokens"],
                input_tokens=a["input_tokens"],
                output_tokens=a["output_tokens"],
                runtime=a["seconds"],
                baseline_steps=b["env_steps"],
                baseline_calls=b["calls"],
                baseline_requests_attempted=b["requests_attempted"],
                baseline_refused_input_tokens=b["refused_input_tokens"],
                baseline_input_tokens=b["input_tokens"],
                baseline_output_tokens=b["output_tokens"],
                baseline_runtime=b["seconds"],
                step_delta=a["env_steps"] - b["env_steps"],
                input_token_delta=a["input_tokens"] - b["input_tokens"],
                output_token_delta=a["output_tokens"] - b["output_tokens"],
                baseline_id=cell["baseline"],
                intervention_id=cell["intervention"],
                receipt_origin=a["origin"],
                episode_sha256=a["episode_sha256"],
            )
        )
    return out


def blind_features(record, kind):
    valid = record["parse_status"] == "valid"
    if kind == "source":
        counts = (
            Counter(g["status"] for g in record["parsed"]["goals"]) if valid else {}
        )
        return dict(
            process_coverage=record["label"],
            coverage_parse_status=record["parse_status"],
            source_unshown_goals=counts["satisfied_unshown"] if valid else None,
            source_unknown_goals=counts["unknown"] if valid else None,
        )
    statuses = (
        Counter(c["status"] for c in record["parsed"]["conditions"]) if valid else {}
    )
    return dict(
        compatibility=record["label"],
        compatibility_parse_status=record["parse_status"],
        **{
            "conditions_" + s: statuses[s] if valid else None
            for s in ("supported", "contradicted", "unknown")
        },
    )


def group_tables(matrix, actual):
    source_table, position_table = [], []
    for scope, rows in (("matrix", matrix), ("actual_context", actual)):
        source_fields = (
            "source_game_alias",
            "source_game_id",
            "source_trajectory_id",
            "target_cohort",
            "example_position",
            "companion_example_id",
        )
        spec = [
            ("source_game", source_fields[:2]),
            ("source_game_cohort", (*source_fields[:2], "target_cohort")),
            ("trajectory", source_fields[:3]),
            ("trajectory_cohort", source_fields[:4]),
            ("trajectory_slot", (*source_fields[:3], "example_position")),
            ("trajectory_cohort_slot", source_fields[:5]),
            ("trajectory_cohort_slot_companion", source_fields),
        ]
        for level, keys in spec:
            for values, group in sorted(grouped(rows, keys).items()):
                labels = dict(zip(keys, values))
                source_table.append(
                    dict(
                        scope=scope,
                        level=level,
                        **{k: labels.get(k) for k in source_fields},
                        **summary(group),
                    )
                )
        position_fields = ("target_cohort", "example_position", "companion_example_id")
        for keys in (position_fields[:1], position_fields[:2], position_fields):
            for vals, group in sorted(grouped(rows, keys).items()):
                labels = dict(zip(keys, vals))
                position_table.append(
                    dict(
                        scope=scope,
                        **{k: labels.get(k) for k in position_fields},
                        **summary(group),
                    )
                )
    return source_table, position_table


def target_table(plan, matrix, episodes):
    groups = grouped(matrix, ["target_task_id"])
    rows = []
    for b in plan["phase_b"]:
        tid = b["target_task_id"]
        cells = groups.get((tid,), [])
        slots = [[r for r in cells if r["example_position"] == j] for j in (1, 2)]
        original = episodes[b["dynamic"]]["success"]
        rows.append(
            dict(
                target_task_id=tid,
                target_cohort=b["target_cohort"],
                target_game_id=episodes[b["SS"]]["target_game_id"],
                history_in_original=len(b["history_slots"]),
                native_static_success=int(episodes[b["SS"]]["success"]),
                original_retrieval_success=int(original),
                eligible_trajectories=len(cells) // 2,
                eligible_source_games=len({r["source_game_id"] for r in cells}),
                distinct_rendered_candidates=len(
                    {r["source_text_sha256"] for r in cells}
                ),
                heterogeneous_at_fixed_position=int(
                    any(len({r["intervention_success"] for r in s}) == 2 for s in slots)
                )
                if cells
                else None,
                some_candidate_succeeds=int(
                    any(r["intervention_success"] for r in cells)
                )
                if cells
                else None,
                candidate_succeeds_where_original_fails=int(
                    not original and any(r["intervention_success"] for r in cells)
                )
                if cells
                else None,
                **summary(cells),
            )
        )
    return rows


def source_target_table(matrix, targets):
    observed = {
        (r["source_trajectory_id"], r["example_position"], r["target_task_id"]): r[
            "outcome_pair"
        ]
        for r in matrix
    }
    return [
        dict(
            source_trajectory_id=h,
            example_position=j,
            **{tid: observed.get((h, j, tid)) for tid in targets},
        )
        for h in sorted({r["source_trajectory_id"] for r in matrix})
        for j in (1, 2)
    ]


def add_attempt_counts(episodes):
    files = {}
    for e in episodes.values():
        refused = []
        if e["termination_reason"] == "native_context_exhausted":
            path = e["path"]
            if path not in files:
                files[path] = (
                    read_gzip(OUT / "episodes" / (e["target_task_id"] + ".jsonl.gz"))
                    if e["origin"] == "new"
                    else lines(ROOT / path)
                )
            row = files[path][e["line"] - 1]
            if e["origin"] == "new":
                row = row["episode"]
            refused = row.get("refused_requests", [])
        e["requests_attempted"] = e["calls"] + len(refused)
        e["refused_input_tokens"] = sum(r["receipt"]["input_tokens"] for r in refused)


def analyze():
    from reporting2 import render
    from signals2 import case_review, signals
    from verify2 import seal

    plan = read(OUT / "intervention_manifest.json")
    eps = {r["execution_id"]: r for r in lines(OUT / "intervention_episodes.jsonl")}
    assert set(eps) == set(plan["executions"])
    add_attempt_counts(eps)
    catalog = lines(OUT / "experience_target_catalog.jsonl")
    games = {r["target_task_id"]: r["task_identity"] for r in catalog}
    src, judges = [
        lines(OUT / n)
        for n in (
            "source_experience_analysis.jsonl",
            "target_compatibility_analysis.jsonl",
        )
    ]
    mat = make_matrix(
        plan,
        eps,
        {r["source_trajectory_id"]: blind_features(r, "source") for r in src},
        {
            (r["target_task_id"], r["source_trajectory_id"]): blind_features(
                r, "compatibility"
            )
            for r in judges
        },
    )
    comparisons_b, interactions = comparisons(plan, eps)
    actual = []
    for row in comparisons_b:
        h = row["source_trajectory_id"]
        if h:
            meta = plan["example_metadata"][h]
            actual.append(
                dict(
                    row,
                    source_game_alias=meta["source_game_alias"],
                    source_game_id=meta["source_game_id"],
                )
            )
    table_source, table_pos = group_tables(mat, actual)
    table_target = target_table(plan, mat, eps)
    for name, rows in (
        ("intervention_comparison", comparisons_b),
        ("two_history_interactions", interactions),
        ("transfer_matrix", mat),
        ("transfer_matrix_by_source", source_target_table(mat, games)),
        ("transfer_by_source", table_source),
        ("transfer_by_position", table_pos),
        ("transfer_by_target", table_target),
    ):
        write_csv(OUT / (name + ".csv"), rows)
    paired = paired_comparisons(comparisons_b, games)
    analysis = signals(mat, src, judges, table_target, games)
    analysis["direct_paired"] = paired
    components = {}
    for c in COHORTS:
        values = {
            name: paired[c][name]["new_wins"] - paired[c][name]["reference_wins"]
            for name in (
                "order_component_all",
                "single_history",
                "H1_with_static",
                "H2_with_static",
                "retrieval_vs_native",
            )
        }
        values["interaction"] = sum(
            r["interaction"] for r in interactions if r["target_cohort"] == c
        )
        assert values["retrieval_vs_native"] == sum(
            values[k]
            for k in (
                "order_component_all",
                "single_history",
                "H1_with_static",
                "H2_with_static",
                "interaction",
            )
        )
        components[c] = values
    analysis["additive_decomposition"] = components
    analysis["b13"] = case_review(mat, actual, src, judges, games)
    analysis["interaction"] = {
        c: dict(
            sorted(
                Counter(
                    str(r["interaction"])
                    for r in interactions
                    if r["target_cohort"] == c
                ).items()
            )
        )
        for c in COHORTS
    }
    analysis["execution_costs"] = {
        k: dict(
            episodes=len(vals),
            requests_attempted=sum(r["requests_attempted"] for r in vals),
            refused_input_tokens=sum(r["refused_input_tokens"] for r in vals),
            **{j: sum(r[j] for r in vals) for j in RESOURCES},
            terminations=dict(Counter(r["termination_reason"] for r in vals)),
        )
        for (k,), vals in grouped(eps.values(), ["origin"]).items()
    }
    save(OUT / "predictive_signal_analysis.json", analysis)
    import importlib.util

    if importlib.util.find_spec("matplotlib"):
        from figure2 import draw

        draw()
    else:
        import subprocess

        from common2 import HERE, ROOT

        subprocess.run(
            [
                str(ROOT / ".venv/Scripts/python.exe"),
                str(HERE / "figure2.py"),
                str(OUT),
            ],
            check=True,
        )
    render(plan, analysis, table_target, table_pos, interactions)
    seal()
    print(
        f"Analyzed {len(mat)} position interventions and {len(interactions)} two-history targets.",
        flush=True,
    )
