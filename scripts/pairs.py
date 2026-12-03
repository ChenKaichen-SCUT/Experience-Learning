"""Paired counts. Complements require an independently verified outcome list."""

from collections import Counter

from common import FAMILIES, METHODS, MODELS, NORM, REPORT, dump, jsonl, table
from normalize import sample_order


def pair_counts(before, after, universe, verified):
    a, b = set(before), set(after)
    result = dict(
        baseline_only=len(a - b), finder_only=len(b - a), joint_failure=len(a & b)
    )
    full = verified and universe is not None
    if universe is not None and (a | b) - universe:
        raise ValueError("Failure IDs outside evaluation universe")
    same = sum(before[q] == after[q] for q in a & b)
    result.update(
        same_family=same,
        changed_family=len(a & b) - same,
        pair_status="verified" if full else "label_sets_only",
        fixed=len(a - b) if full else None,
        regressed=len(b - a) if full else None,
        both_wrong=len(a & b) if full else None,
        both_correct=len(universe - (a | b)) if full else None,
    )
    assert len(a) - len(b) == result["baseline_only"] - result["finder_only"]
    if full:
        assert sum(
            result[k] for k in ("fixed", "regressed", "both_wrong", "both_correct")
        ) == len(universe)
    return result


def family_matrix(before, after, universe, verified):
    full = verified and universe is not None
    missing = "CORRECT" if full else "UNLISTED"
    ids = universe if full else before.keys() | after.keys()
    return Counter((before.get(q, missing), after.get(q, missing)) for q in ids)


def export(configs, audit, universe, destination=REPORT):
    transitions, matrices, flows, profile = [], [], [], {}
    for model in MODELS:
        target = configs[model, "finder"]
        for method in METHODS[:-1]:
            base = configs[model, method]
            full = (
                audit[model, method]["complement_verified"]
                and audit[model, "finder"]["complement_verified"]
            )
            head = dict(model=model, baseline=method, target="finder")
            counts = pair_counts(base, target, universe, full)
            transitions.append(
                dict(
                    **head,
                    **counts,
                    universe=len(universe) if universe is not None else None,
                )
            )
            matrix = family_matrix(base, target, universe, full)
            absence = "CORRECT" if full else "UNLISTED"
            labels = [
                *FAMILIES,
                "UNKNOWN",
                *sorted(
                    (set(base.values()) | set(target.values()))
                    - set(FAMILIES)
                    - {"UNKNOWN"}
                ),
            ]
            eligible = labels + [absence]
            for x in eligible:
                for y in eligible:
                    if not full and x == y == absence:
                        continue
                    matrices.append(
                        dict(
                            **head,
                            pair_status=counts["pair_status"],
                            before=x,
                            after=y,
                            n=matrix[x, y],
                        )
                    )
            for f in sorted(
                labels, key=lambda f: (-sum(v == f for v in target.values()), f)
            ):
                n0, n1 = (
                    sum(v == f for v in base.values()),
                    sum(v == f for v in target.values()),
                )
                leave, enter, stay = (
                    matrix[f, absence],
                    matrix[absence, f],
                    matrix[f, f],
                )
                flows.append(
                    dict(
                        **head,
                        pair_status=counts["pair_status"],
                        family=f,
                        baseline_count=n0,
                        finder_count=n1,
                        finder_minus_baseline=n1 - n0,
                        listed_incidence_delta_pp=round(
                            100 * (n1 - n0) / len(universe), 4
                        )
                        if universe
                        else None,
                        listed_composition_delta_pp=round(
                            100 * (n1 / len(target) - n0 / len(base)), 4
                        ),
                        stayed_same_family=stay,
                        other_failure_to_family=n1 - stay - enter,
                        family_to_other_failure=n0 - stay - leave,
                        baseline_only_in_family=leave,
                        finder_only_in_family=enter,
                        baseline_family_fixed_pct=round(100 * leave / n0, 4)
                        if full and n0
                        else None,
                    )
                )
        others = METHODS[:-1]
        confirmed_alt = set().union(
            *(
                set(target) - configs[model, m].keys()
                for m in others
                if audit[model, m]["complement_verified"]
            )
        )
        joint = set(target).intersection(*(configs[model, m] for m in others))
        ambiguous = set(target) - confirmed_alt - joint
        # Conditional only: Figure 1's judged-correct total + published failure IDs constrain
        # the number of non-correct, unlisted items (their identities remain unknown).
        incomplete = [m for m in others if not audit[model, m]["complement_verified"]]
        unresolved_gap = None
        if universe is not None and len(incomplete) == 1:
            gap = audit[model, incomplete[0]]["fig1_partition_gap"]
            unresolved_gap = max(0, gap) if gap is not None and gap >= 0 else None
        upper = len(target) - len(joint)
        lower = (
            len(confirmed_alt)
            if unresolved_gap is None
            else max(len(confirmed_alt), upper - unresolved_gap)
        )
        by_family = {}
        for f in [*FAMILIES, "UNKNOWN"]:
            selected = {q for q, c in target.items() if c == f}
            by_family[f] = dict(
                all_four_listed=len(selected & joint),
                verified_other_correct=len(selected & confirmed_alt),
                other_outcome_unresolved=len(selected & ambiguous),
            )
        profile[model] = dict(
            finder_failed=len(target),
            all_four_listed=len(joint),
            verified_other_correct=len(confirmed_alt),
            other_outcome_unresolved=len(ambiguous),
            by_family=by_family,
            other_correct_count_bounds_without_cross_figure_assumption=[
                len(confirmed_alt),
                upper,
            ],
            conditional_other_correct_bounds_assuming_fig1_correct_totals=[
                lower,
                upper,
            ],
            unlisted_noncorrect_budget_fig1=unresolved_gap,
            figure_condition="Only if Figure 1 correct totals describe the same runs and the released failure IDs are a subset of their non-correct IDs.",
        )
    for name, rows in (
        ("transitions", transitions),
        ("transition_by_family", matrices),
        ("family_flows", flows),
    ):
        table(destination / (name + ".csv"), rows[0].keys(), rows)
    common = set.intersection(*(set(configs[m, "finder"]) for m in MODELS))
    profile["cross_model_same_ids"] = dict(
        failed_all_three=len(common),
        same_primary_family_all_three={
            f: sum(all(configs[m, "finder"][q] == f for m in MODELS) for q in common)
            for f in FAMILIES
        },
        unit="one distinct held-out query across three backbones; descriptive only",
    )
    dump(destination / "residual_profile.json", profile)
    return transitions, flows, profile


def paired_examples(configs, audit, universe, buffers):
    """Illustrate observable pair patterns; these are not behavioral-reason samples."""
    model = "deepseek"
    if not all(
        audit[model, m]["complement_verified"] for m in ("vanilla", "hiexp", "finder")
    ):
        return jsonl(REPORT / "paired_cases.redacted.jsonl", [])
    v, h, f, a = [configs[model, m] for m in ("vanilla", "hiexp", "finder", "ace")]
    groups = [
        ("all_four_SR", {q for q in f if all(x.get(q) == "SR" for x in (v, h, f, a))}),
        ("vanilla_correct_finder_SR", {q for q in f if q not in v and f[q] == "SR"}),
        ("vanilla_PC_finder_SR", {q for q in f if v.get(q) == "PC" and f[q] == "SR"}),
        ("vanilla_PC_finder_correct", {q for q in v if v[q] == "PC" and q not in f}),
    ]
    examples, private = [], []
    for i, (pattern, ids) in enumerate(groups, 1):
        if not ids:
            continue
        q = sample_order(ids, model)[0]
        case = f"P-{i:03d}"
        statuses = {
            m: configs[model, m].get(
                q, "CORRECT" if audit[model, m]["complement_verified"] else "UNLISTED"
            )
            for m in METHODS
        }
        examples.append(
            dict(
                case_id=case,
                model=model,
                method_results=statuses,
                pattern=pattern,
                eligible=len(ids),
                evidence="L0_paired_labels",
                action_and_cause="unobserved",
            )
        )
        hashes = {
            r["method"]: r["row_sha256"]
            for r in buffers["trajectory"]
            if r["model"] == model and r["query_id"] == q
        }
        private.append(dict(case_id=case, query_id=q, source_row_hashes=hashes))
    jsonl(NORM / "paired_case_map.jsonl", private)
    jsonl(REPORT / "paired_cases.redacted.jsonl", examples)
