"""Descriptive, outcome-blind covariates compared within targets, with explicit ties and abstentions."""

from collections import Counter, defaultdict
from itertools import combinations
from math import sqrt
from statistics import mean

import numpy as np
from analyze_transfer import grouped, summary
from common2 import COHORTS, ZERO, relative
from contrasts2 import paired_comparisons


def avg(values):
    values = list(values)
    return mean(values) if values else None


def average_ranks(values):
    sorted_indices = sorted(range(len(values)), key=values.__getitem__)
    ranks = [0.0] * len(values)
    i = 0
    while i < len(ranks):
        j = i + 1
        while j < len(ranks) and values[sorted_indices[i]] == values[sorted_indices[j]]:
            j += 1
        for idx in sorted_indices[i:j]:
            ranks[idx] = (i + j + 1) / 2
        i = j
    return ranks


def within_score(xs, ys):
    if len(set(xs)) < 2 or len(set(ys)) < 2:
        return None
    rx, ry = average_ranks(xs), average_ranks(ys)
    mx, my = mean(rx), mean(ry)
    cross = sum((x - mx) * (y - my) for x, y in zip(rx, ry))
    denom = sqrt(sum((x - mx) ** 2 for x in rx) * sum((y - my) ** 2 for y in ry))
    pairs = [
        (x - u) * (y - v)
        for (x, y), (u, v) in combinations(zip(xs, ys), 2)
        if x != u and y != v
    ]
    assert pairs
    return cross / denom, sum(p > 0 for p in pairs) / len(pairs)


def estimates(values, games):
    """Each target contributes one value. Visible-cluster resampling preserves target weights."""
    if not values:
        return dict(targets=0, mean=None, target_95=None, visible_cluster_95=None)
    ids = list(values)
    v = np.array([values[t] for t in ids], dtype=float)
    words = [games[t]["official_task"] for t in ids]
    unique = list(dict.fromkeys(words))
    idx = np.array([unique.index(x) for x in words])
    counts = np.bincount(idx)
    totals = np.bincount(idx, weights=v)
    draw = np.random.default_rng(42).integers(len(v), size=(10000, len(v)))
    cluster = np.random.default_rng(42).integers(len(unique), size=(10000, len(unique)))
    q = lambda x: np.percentile(x, [2.5, 97.5]).tolist()
    return dict(
        targets=len(ids),
        visible_clusters=len(unique),
        mean=float(v.mean()),
        target_95=q(v[draw].mean(axis=1)),
        visible_cluster_95=q(totals[cluster].sum(axis=1) / counts[cluster].sum(axis=1)),
    )


def predictors(rows, games, distinct):
    measures = {
        "similarity": lambda r: -r["embedding_distance"],
        "length_tokens": lambda r: r["trajectory_tokens"],
        "source_steps": lambda r: r["source_env_steps"],
        "repeat_actions": lambda r: r["repeated_actions"],
        "no_effect_feedback": lambda r: r["no_effect_feedback"],
        "source_successes": lambda r: r["source_successes"],
        "coverage": lambda r: {"complete": 1, "partial": 0}.get(r["process_coverage"]),
        "compatibility": lambda r: {"helpful": 1, "misleading": 0}.get(
            r["compatibility"]
        ),
        "conditions_supported": lambda r: r["conditions_supported"],
        "conditions_contradicted": lambda r: r["conditions_contradicted"],
        "conditions_unknown": lambda r: r["conditions_unknown"],
        "source_unshown_goals": lambda r: r["source_unshown_goals"],
    }
    strats = grouped(rows, ["target_task_id", "example_position"])
    result = {}
    for name, get in measures.items():
        rho, con = defaultdict(list), defaultdict(list)
        ns = used_cells = eligible = abstain = 0
        for (tid, pos), group in strats.items():
            if distinct:
                group = list({r["source_text_sha256"]: r for r in group}.values())
            pairs = [(get(r), r["transfer_delta"]) for r in group]
            abstain += sum(x is None for x, y in pairs)
            pairs = [(x, y) for x, y in pairs if x is not None]
            eligible += len(pairs)
            if not pairs:
                continue
            v = within_score(*zip(*pairs))
            if v is not None:
                rho[tid].append(v[0])
                con[tid].append(v[1])
                ns += 1
                used_cells += len(pairs)
        result[name] = dict(
            total_target_slots=len(strats),
            informative_target_slots=ns,
            assessed_cells=eligible,
            abstaining_cells=abstain,
            cells_in_informative_slots=used_cells,
            spearman=estimates({t: mean(v) for t, v in rho.items()}, games),
            concordance=estimates({t: mean(v) for t, v in con.items()}, games),
        )
    return result


def document_similarity(rows, games):
    slots = grouped(rows, ["target_task_id", "example_position"])
    result = {}
    for mode in ("equal_source_game", "original_shortest"):
        correlations = defaultdict(list)
        concordances = defaultdict(list)
        for (tid, position), candidates in slots.items():
            values = []
            for attempts in grouped(candidates, ["source_game_id"]).values():
                if mode == "original_shortest":
                    attempts = [r for r in attempts if r["original_shortest_attempt"]]
                    assert len(attempts) == 1
                assert len({r["embedding_distance"] for r in attempts}) == 1
                values.append(
                    (
                        -attempts[0]["embedding_distance"],
                        mean(r["transfer_delta"] for r in attempts),
                    )
                )
            score = within_score(*zip(*values))
            if score:
                correlations[tid].append(score[0])
                concordances[tid].append(score[1])
        result[mode] = dict(
            informative_target_slots=sum(map(len, correlations.values())),
            spearman=estimates({t: mean(v) for t, v in correlations.items()}, games),
            concordance=estimates({t: mean(v) for t, v in concordances.items()}, games),
        )
    return result


def helpful_vs_abstention(rows, games):
    """Selective judgment: compare observed outcomes without assigning abstentions a polarity."""
    result = {}
    for mode in ("valid_labels", "including_native_or_invalid"):
        matches = defaultdict(list)
        baseline = {}
        for (tid, position), candidates in grouped(
            rows, ["target_task_id", "example_position"]
        ).items():
            if mode == "valid_labels":
                candidates = [
                    r for r in candidates if r["compatibility_parse_status"] == "valid"
                ]
            groups = grouped(candidates, ["compatibility"])
            if ("helpful",) not in groups or ("uncertain",) not in groups:
                continue
            difference = mean(r["transfer_delta"] for r in groups["helpful",]) - mean(
                r["transfer_delta"] for r in groups["uncertain",]
            )
            matches[tid].append(difference)
            baseline[tid] = candidates[0]["baseline_success"]
        per_target = {t: mean(v) for t, v in matches.items()}
        result[mode] = dict(
            target_slots=sum(map(len, matches.values())),
            all=estimates(per_target, games),
            static_won=estimates(
                {t: v for t, v in per_target.items() if baseline[t]}, games
            ),
            static_failed=estimates(
                {t: v for t, v in per_target.items() if not baseline[t]}, games
            ),
        )
    return result


def rank_detail(rows, games):
    slots = grouped(rows, ["target_task_id", "example_position"])
    counts = Counter()
    ids = defaultdict(list)
    diffs = defaultdict(list)
    for (tid, pos), g in slots.items():
        high = [r["intervention_success"] for r in g if r["embedding_rank"] == 1]
        low = [r["intervention_success"] for r in g if r["embedding_rank"] > 1]
        assert high
        counts["target_slots"] += 1
        counts["top_contains_an_outcome_max"] += max(high) == max(high + low)
        counts["all_top_attain_max"] += min(high) == max(high + low)
        if len(set(high + low)) > 1:
            counts["outcome_variable_slots"] += 1
            counts["top_contains_max_in_variable_slots"] += bool(max(high))
            counts["all_top_attain_max_in_variable_slots"] += bool(min(high))
        if low:
            counts["higher_and_lower_ranks"] += 1
            diffs[tid].append(mean(high) - mean(low))
            for name, cond in (
                ("lower_win_top_all_fail", max(low) > max(high)),
                ("lower_win_some_top_fail", max(low) > min(high)),
                ("top_win_lower_all_fail", max(high) > max(low)),
            ):
                if cond:
                    counts[name] += 1
                    ids[name].append([tid, pos])
            if not g[0]["baseline_success"] and max(low):
                counts["lower_rank_gain_after_static_failure"] += 1
                ids["lower_rank_gain_after_static_failure"].append([tid, pos])
    return dict(
        counts=dict(counts),
        examples=ids,
        top_minus_lower_mean_success=estimates(
            {t: mean(v) for t, v in diffs.items()}, games
        ),
    )


def siblings(rows):
    groups = grouped(rows, ["target_task_id", "example_position", "source_game_alias"])
    counts = Counter()
    changed = []
    by_game = defaultdict(Counter)
    for (tid, p, alias), vals in groups.items():
        if len(vals) < 2:
            continue
        assert len({r["embedding_distance"] for r in vals}) == 1
        seen = {}
        for r in vals:
            h, y = r["source_text_sha256"], r["intervention_success"]
            assert h not in seen or y == seen[h]
            seen[h] = y
        kind = (
            "distinct_visible_attempts"
            if len(seen) > 1
            else "identical_visible_attempts"
        )
        counts[kind] += 1
        by_game[alias][kind] += 1
        if len(set(seen.values())) > 1:
            counts["different_outcomes"] += 1
            by_game[alias]["different_outcomes"] += 1
            changed.append(
                dict(
                    target_task_id=tid,
                    position=p,
                    source_game=alias,
                    outcomes={
                        r["source_trajectory_id"]: r["intervention_success"]
                        for r in vals
                    },
                )
            )
    return dict(counts=dict(counts), source_games=by_game, discordant=changed)


def source_profile(rows):
    per = {}
    for (hid,), g in grouped(rows, ["source_trajectory_id"]).items():
        by_t = grouped(g, ["target_task_id"])
        r = summary(g)
        r["gain_target_ids"] = sorted(
            {x["target_task_id"] for x in g if x["transfer_delta"] > 0}
        )
        r["loss_target_ids"] = sorted(
            {x["target_task_id"] for x in g if x["transfer_delta"] < 0}
        )
        r["opposite_signs_on_different_targets"] = bool(
            r["gain_target_ids"] and r["loss_target_ids"]
        )
        r["majority_of_all_eligible_targets_positive_mean"] = (
            sum(mean(x["transfer_delta"] for x in v) > 0 for v in by_t.values())
            > len(by_t) / 2
        )
        r["positive_target_position_cells_majority"] = r["positive"] > len(g) / 2
        per[hid] = r
    return per


def source_balanced(rows):
    """Give each source game equal weight; position and attempts averaged within target/source."""
    out = {}
    for name in ("process_coverage", "compatibility"):
        groups = grouped(rows, [name, "source_game_alias", "target_task_id"])
        per = defaultdict(lambda: defaultdict(list))
        for (label, alias, tid), g in groups.items():
            per[label][alias].append(mean(r["transfer_delta"] for r in g))
        out[name] = {
            lab: dict(
                source_games=len(d),
                equal_source_game_mean=avg(mean(v) for v in d.values()),
                by_source={alias: mean(v) for alias, v in d.items()},
            )
            for lab, d in per.items()
        }
    return out


def analyze_annotations(src, judges):
    import json

    out = {}
    for kind, rows in (("source", src), ("compatibility", judges)):
        unique = {r["request_sha256"]: r for r in rows}
        quotes = [e for r in unique.values() for e in r["evidence"]]
        provenance = Counter()
        for r in unique.values():
            data = json.loads(r["request"]["messages"][1]["content"])
            for e in r["evidence"]:
                fields = sorted(
                    k
                    for k, text in data.items()
                    if k.startswith(e["side"])
                    and isinstance(text, str)
                    and e["quote"]
                    and e["quote"] in text
                )
                provenance[" + ".join(fields) if fields else "unmatched"] += 1
        usage = [(r.get("response") or {}).get("usage", {}) for r in unique.values()]
        out[kind] = dict(
            logical=len(rows),
            unique=len(unique),
            labels=dict(Counter(r["label"] for r in rows)),
            unique_labels=dict(Counter(r["label"] for r in unique.values())),
            parse_status=dict(Counter(r["parse_status"] for r in rows)),
            finish_reasons=dict(
                Counter(str(r["finish_reason"]) for r in unique.values())
            ),
            evidence_quotes=len(quotes),
            exact_quotes=sum(e["exact"] for e in quotes),
            exact_quote_fields=dict(provenance),
            prompt_tokens=sum(u.get("prompt_tokens", 0) for u in usage),
            completion_tokens=sum(u.get("completion_tokens", 0) for u in usage),
            seconds=sum(r["seconds"] for r in unique.values()),
        )
    statuses = Counter()
    examples = {}
    for r in judges:
        if r["parse_status"] == "valid":
            for condition in r["parsed"]["conditions"]:
                status = condition["status"]
                statuses[status] += 1
                if status not in examples:
                    exact = {(e["side"], e["quote"]): e["exact"] for e in r["evidence"]}
                    examples[status] = dict(
                        source_trajectory_id=r["source_trajectory_id"],
                        target_task_id=r["target_task_id"],
                        request_sha256=r["request_sha256"],
                        judgment=r["label"],
                        raw_condition=condition,
                        **{
                            side + "_exact": sum(
                                exact[side, q] for q in condition[side + "_evidence"]
                            )
                            for side in ("source", "target")
                        },
                    )
    out["compatibility"]["condition_status_logical_counts"] = dict(statuses)
    out["compatibility"]["first_condition_by_status"] = examples
    return out


def signals(matrix, src, judges, targets, games):
    result = dict(annotations=analyze_annotations(src, judges), cohorts={})
    for c in COHORTS:
        rows = [r for r in matrix if r["target_cohort"] == c]
        tg = [t for t in targets if t["target_cohort"] == c]
        group_outputs = {}
        for keys in (
            ["process_coverage"],
            ["compatibility"],
            ["embedding_rank"],
            ["example_position"],
            ["baseline_success", "embedding_rank"],
            ["baseline_success", "compatibility"],
            ["baseline_success", "process_coverage"],
        ):
            group_outputs["/".join(keys)] = [
                dict(**dict(zip(keys, k)), **summary(g))
                for k, g in sorted(grouped(rows, keys).items())
            ]
        # Slot 1 and slot 2 also switch the static companion. Aggregate candidates inside each target first.
        by_t = grouped(rows, ["target_task_id"])
        diff = {
            t: mean(r["intervention_success"] for r in g if r["example_position"] == 1)
            - mean(r["intervention_success"] for r in g if r["example_position"] == 2)
            for (t,), g in by_t.items()
        }
        slot_pairs = grouped(rows, ["target_task_id", "source_trajectory_id"])
        flips = sum(
            g[0]["intervention_success"] != g[1]["intervention_success"]
            for g in slot_pairs.values()
        )
        result["cohorts"][c] = dict(
            cells=len(rows),
            eligible_targets=len(by_t),
            no_candidate_targets=len(tg) - len(by_t),
            target_heterogeneity=sum(
                t["heterogeneous_at_fixed_position"] or 0 for t in tg
            ),
            diagnostic_oracle_improvements=[
                t["target_task_id"]
                for t in tg
                if t["candidate_succeeds_where_original_fails"]
            ],
            strata=group_outputs,
            within_target=predictors(rows, games, False),
            distinct_text_sensitivity=predictors(rows, games, True),
            source_document_similarity=document_similarity(rows, games),
            helpful_vs_abstention=helpful_vs_abstention(rows, games),
            ranking=rank_detail(rows, games),
            same_source=siblings(rows),
            by_trajectory=source_profile(rows),
            source_game_balanced=source_balanced(rows),
            position1_minus_position2=estimates(diff, games),
            position_outcome_discordant_pairs=flips,
            position_source_target_pairs=len(slot_pairs),
        )
    result["pooled_trajectory_profile"] = source_profile(matrix)
    by_source = {}
    for (hid,), group in grouped(matrix, ["source_trajectory_id"]).items():
        comparisons = []
        for (tid,), pair in grouped(group, ["target_task_id"]).items():
            a, b = sorted(pair, key=lambda r: r["example_position"])
            assert a["baseline_id"] == b["baseline_id"]
            for label, x, y in (
                ("slot1_vs_SS", a["intervention_success"], a["baseline_success"]),
                ("slot2_vs_SS", b["intervention_success"], b["baseline_success"]),
                (
                    "slot1_vs_slot2",
                    a["intervention_success"],
                    b["intervention_success"],
                ),
            ):
                comparisons.append(
                    dict(
                        target_task_id=tid,
                        target_cohort=a["target_cohort"],
                        contrast=label,
                        intervention_success=x,
                        baseline_success=y,
                    )
                )
        by_source[hid] = paired_comparisons(comparisons, games)
    result["paired_by_fixed_source"] = by_source
    return result


def case_review(mat, actual, src, judges, games):
    hid = "B13-r1"
    matrix = [r for r in mat if r["source_trajectory_id"] == hid]
    actual = [
        dict(r, contrast="actual_B13_added")
        for r in actual
        if r["source_trajectory_id"] == hid
    ]
    assert len({r["target_task_id"] for r in actual}) == len(actual) == 58
    source = next(r for r in src if r["source_trajectory_id"] == hid)
    judgments = {
        r["target_task_id"]: r["label"]
        for r in judges
        if r["source_trajectory_id"] == hid
    }
    evidence = ZERO / "diagnostics/historical_clean_replay.json"
    paired_rows = list(actual)
    for r in matrix:
        paired_rows.append(dict(r, contrast=f"position_{r['example_position']}_vs_SS"))
    out = dict(
        source_judgment=dict(
            request_sha256=source["request_sha256"],
            label=source["label"],
            parsed=source["parsed"],
            parse_status=source["parse_status"],
            evidence=source["evidence"],
            raw=source["raw_output"],
        ),
        historic_hidden_evidence_only=relative(evidence),
        paired=paired_comparisons(paired_rows, games),
        cohorts={},
    )
    for c in COHORTS:
        a = [r for r in actual if r["target_cohort"] == c]
        m = [r for r in matrix if r["target_cohort"] == c]
        assert len(a) == (31 if c == "U" else 27)
        d = {}
        for name, rows in (
            ("actual", a),
            ("slot1", [r for r in m if r["example_position"] == 1]),
            ("slot2", [r for r in m if r["example_position"] == 2]),
        ):
            per_label = defaultdict(list)
            for r in rows:
                per_label[judgments[r["target_task_id"]]].append(r)
            d[name] = dict(
                **summary(rows),
                removal_restores=[
                    r["target_task_id"] for r in rows if r["transfer_delta"] == -1
                ],
                removal_loses_win=[
                    r["target_task_id"] for r in rows if r["transfer_delta"] == 1
                ],
                by_companion={
                    k[0]: summary(g)
                    for k, g in grouped(rows, ["companion_example_id"]).items()
                },
                by_blind_label={k: summary(g) for k, g in per_label.items()},
            )
        out["cohorts"][c] = d
    return out
