"""Prespecified matched estimands and instance-sensitive goal checks."""

import math
import random
from collections import Counter


def quantile(xs, p):
    i = (len(xs) - 1) * p
    return xs[int(i)] + (xs[math.ceil(i)] - xs[int(i)]) * (i - int(i))


def classify(a, b):
    if a is None or b is None:
        return "unknown"
    if a == b:
        return "both_win" if a else "both_fail"
    return "rescue" if b else "regression"


def paired(rows, baseline, arm, bootstrap=True):
    bins = Counter()
    strata = {}
    floor_groups = {}
    bounds = [0, 0]
    ds = []
    for r in rows:
        x, y = r[baseline], r[arm]
        category = classify(x, y)
        bins[category] += 1
        diffs = [
            int(b) - int(a)
            for a in ([False, True] if x is None else [x])
            for b in ([False, True] if y is None else [y])
        ]
        bounds[0] += min(diffs)
        bounds[1] += max(diffs)
        if category != "unknown":
            d = int(y) - int(x)
            strata.setdefault(r["kind"], []).append(d)
            floor_groups.setdefault(r["floor"], []).append(d)
            ds.append(d)
    n = len(ds)
    diff = sum(ds) / n if n else None
    ci = None
    floor_ci = None
    if bootstrap and n:
        rng = random.Random(120602)

        def average(xs):
            return sum(xs) / len(xs)

        samples = sorted(
            average([average(rng.choices(v, k=len(v))) for v in strata.values()])
            for _ in range(10000)
        )
        ci = [quantile(samples, p) for p in (0.025, 0.975)]
        if any(len(g) > 1 for g in floor_groups.values()):
            means = [average(v) for v in floor_groups.values()]
            rng = random.Random(120602)
            bs = sorted(average(rng.choices(means, k=len(means))) for _ in range(10000))
            floor_ci = [quantile(bs, p) for p in (0.025, 0.975)]
    m = bins["rescue"] + bins["regression"]
    sm = min(bins["rescue"], bins["regression"])
    return dict(
        from_arm=baseline,
        to_arm=arm,
        planned=len(rows),
        both_scored=n,
        **{
            k: bins[k]
            for k in ("rescue", "regression", "both_win", "both_fail", "unknown")
        },
        net_wins=sum(ds),
        difference=diff,
        reference_wins=sum(r[baseline] is True for r in rows),
        worst_best=[v / len(rows) for v in bounds] if rows else None,
        equal_kind_difference=sum(sum(v) / len(v) for v in strata.values())
        / len(strata)
        if strata
        else None,
        paired_95=ci,
        floors=len(floor_groups),
        floor_equal=sum(sum(v) / len(v) for v in floor_groups.values())
        / len(floor_groups)
        if floor_groups
        else None,
        repeated_floor_interval=floor_ci,
        exploratory_mcnemar=min(
            1, 2 * sum(math.comb(m, j) for j in range(sm + 1)) / 2**m
        )
        if m
        else 1.0,
    )


def milestones(kind, raw, es):
    from alf1_metrics import command_objects

    picked = set()
    processed = set()
    delivered = set()
    processed_delivered = set()
    lamp = False
    first = {}
    for r, e in zip(raw, es, strict=True):
        ids = command_objects(r["command"])
        tags = e["goal_events"]
        for tag in tags:
            first.setdefault(tag, e["d"])
        if "target_pickup" in tags:
            picked.add(ids[0])
        if "required_processing" in tags and ids[0] in picked:
            processed.add(ids[0])
        if "target_placed_in_requested_destination" in tags and ids[0] in picked:
            delivered.add(ids[0])
            if ids[0] in processed:
                processed_delivered.add(ids[0])
        if "lamp_used_while_holding_target" in tags:
            lamp = True
    complete = bool(
        {
            1: delivered,
            2: lamp,
            3: processed_delivered,
            4: processed_delivered,
            5: processed_delivered,
            6: len(delivered) >= 2,
        }[kind]
    )
    return dict(
        distinct_targets_taken=len(picked),
        distinct_processed_after_pickup=len(processed),
        distinct_targets_delivered=len(delivered),
        distinct_processed_then_delivered=len(processed_delivered),
        lamp_used_while_holding_target=lamp,
        complete_observed_substeps=complete,
        first_decisions=first,
    )
