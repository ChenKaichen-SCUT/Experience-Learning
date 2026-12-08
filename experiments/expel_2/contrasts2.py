"""Target-level comparisons and the additive identity for the observed retrieval effect."""

from collections import defaultdict

from common2 import COHORTS


def binary_label(a, b):
    if a == b:
        return "both_win" if a else "both_fail"
    return "gain" if a else "loss"


def comparisons(plan, episodes):
    rows, interactions = [], []
    for b in plan["phase_b"]:
        tid, cohort = b["target_task_id"], b["target_cohort"]
        slots, dyn, static = b["history_slots"], b["dynamic_ids"], b["static_ids"]

        def add(name, new, old, pos=None, companion=None, source=None):
            a, c = episodes[new], episodes[old]
            delta = int(a["success"]) - int(c["success"])
            rows.append(
                dict(
                    contrast=name,
                    target_task_id=tid,
                    target_cohort=cohort,
                    split=COHORTS[cohort],
                    history_count=len(slots),
                    example_position=pos,
                    companion_example_id=companion,
                    source_trajectory_id=source,
                    reference_id=old,
                    intervention_id=new,
                    baseline_success=int(c["success"]),
                    intervention_success=int(a["success"]),
                    transfer_delta=delta,
                    outcome_pair=binary_label(a["success"], c["success"]),
                    baseline_termination=c["termination_reason"],
                    intervention_termination=a["termination_reason"],
                    step_delta=a["env_steps"] - c["env_steps"],
                    input_token_delta=a["input_tokens"] - c["input_tokens"],
                    output_token_delta=a["output_tokens"] - c["output_tokens"],
                )
            )
            return delta

        total = add("retrieval_vs_native", b["dynamic"], b["SS"])
        if not slots:
            add("static_only_all", b["dynamic"], b["SS"])
            if dyn != static:
                assert sorted(dyn) == sorted(static)
                add("static_only_reversed", b["dynamic"], b["SS"])
        order_key = b["dynamic"] if not slots else b.get("matched_SS", b["SS"])
        order = add("order_component_all", order_key, b["SS"])
        history = add("history_component_all", b["dynamic"], order_key)
        assert total == order + history
        if slots:
            add("history_used_matched", b["dynamic"], order_key)
        if len(slots) == 1:
            j = slots[0] - 1
            add(
                "single_history",
                b["dynamic"],
                b["matched_SS"],
                j + 1,
                dyn[1 - j],
                dyn[j],
            )
            add("single_static_order", b["matched_SS"], b["SS"])
        if len(slots) == 2:
            add("double_joint", b["HH"], b["SS"])
            h1 = add("H1_with_static", b["HS"], b["SS"], 1, static[1], dyn[0])
            h1_other = add("H1_with_history", b["HH"], b["SH"], 1, dyn[1], dyn[0])
            h2 = add("H2_with_static", b["SH"], b["SS"], 2, static[0], dyn[1])
            h2_other = add("H2_with_history", b["HH"], b["HS"], 2, dyn[0], dyn[1])
            interaction = h1_other - h1
            assert interaction == h2_other - h2 and total == h1 + h2 + interaction
            interactions.append(
                dict(
                    target_task_id=tid,
                    target_cohort=cohort,
                    H1=dyn[0],
                    H2=dyn[1],
                    **{
                        k: int(episodes[b[k]]["success"])
                        for k in ("SS", "HS", "SH", "HH")
                    },
                    H1_static=h1,
                    H1_history=h1_other,
                    H2_static=h2,
                    H2_history=h2_other,
                    interaction=interaction,
                )
            )
    return rows, interactions


def paired_comparisons(rows, games):
    from analysis1 import paired, rng_design

    groups = defaultdict(list)
    for row in rows:
        groups[(row["target_cohort"], row["contrast"])].append(row)
    out, designs = {}, {}
    for (c, k), group in groups.items():
        ids = tuple(r["target_task_id"] for r in group)
        assert len(ids) == len(set(ids))
        sample = [games[t] for t in ids]
        if ids not in designs:
            designs[ids] = rng_design(sample)
        out.setdefault(c, {})[k] = paired(
            sample,
            [r["intervention_success"] for r in group],
            [r["baseline_success"] for r in group],
            designs[ids],
        )
    return out
