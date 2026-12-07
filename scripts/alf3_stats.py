"""Game-paired four-arm contrasts, preserving every arm when resampling games/floors."""

import itertools
import math
import random
from collections import defaultdict
from statistics import mean

PAIRS = {
    "ST-S": ("S", "ST"),
    "T-O": ("O", "T"),
    "S-O": ("O", "S"),
    "ST-T": ("T", "ST"),
    "ST-O": ("O", "ST"),
}
ARMS = ("O", "T", "S", "ST")
MEASURES = (*PAIRS, "interaction")


def observed(g, key):
    if key == "interaction":
        if any(g[a] is None for a in ARMS):
            return None
        return int(g["ST"]) - int(g["S"]) - int(g["T"]) + int(g["O"])
    a, b = PAIRS[key]
    return None if g[a] is None or g[b] is None else int(g[b]) - int(g[a])


def limits(g, key):
    arms = ARMS if key == "interaction" else PAIRS[key]
    missing = [a for a in arms if g[a] is None]
    vals = [
        observed(dict(g, **dict(zip(missing, v))), key)
        for v in itertools.product((False, True), repeat=len(missing))
    ]
    return min(vals), max(vals)


def pct(xs):
    if not xs:
        return None
    xs.sort()
    out = []
    for q in (0.025, 0.975):
        pos = (len(xs) - 1) * q
        lo = int(pos)
        out.append(xs[lo] + (xs[math.ceil(pos)] - xs[lo]) * (pos - lo))
    return out


def describe(games):
    groups = defaultdict(list)
    floors = defaultdict(list)
    for g in games:
        groups[g["kind"]].append(g)
        floors[g["floor"]].append(g)
    rates = {
        a: dict(
            planned=len(games),
            scored=sum(g[a] is not None for g in games),
            won=sum(g[a] is True for g in games),
            lost=sum(g[a] is False for g in games),
            unknown=sum(g[a] is None for g in games),
            not_started=sum(
                g.get("statuses", {}).get(a) == "not_started" for g in games
            ),
        )
        for a in ARMS
    }
    for r in rates.values():
        r.update(
            planned_rate=r["won"] / r["planned"] if r["planned"] else None,
            scored_rate=r["won"] / r["scored"] if r["scored"] else None,
        )
    out = {}
    for key in MEASURES:
        vals = [observed(g, key) for g in games]
        known = [v for v in vals if v is not None]
        bykind = [
            vs
            for gs in groups.values()
            if (vs := [observed(g, key) for g in gs if observed(g, key) is not None])
        ]
        byfloor = [
            vs
            for gs in floors.values()
            if (vs := [observed(g, key) for g in gs if observed(g, key) is not None])
        ]
        bounds = [limits(g, key) for g in games]
        r = dict(
            planned=len(games),
            joint_scored=len(known),
            unknown=len(games) - len(known),
            sum_observed=sum(known),
            difference=mean(known) if known else None,
            observed_sum_over_planned=sum(known) / len(games) if games else None,
            equal_kind=mean(mean(v) for v in bykind) if bykind else None,
            equal_floor=mean(mean(v) for v in byfloor) if byfloor else None,
            bound_over_planned=[mean(b[i] for b in bounds) for i in (0, 1)]
            if bounds
            else None,
        )
        if key in PAIRS:
            a, b = PAIRS[key]

            def select(x, y):
                return [g["case"] for g in games if g[a] is x and g[b] is y]

            resc, reg, win, fail = (
                select(False, True),
                select(True, False),
                select(True, True),
                select(False, False),
            )
            r.update(
                rescues=resc,
                regressions=reg,
                both_win=win,
                both_fail=fail,
                reference_wins=sum(g[a] is True for g in games),
                both_win_step_delta={
                    g["case"]: g["steps"][b] - g["steps"][a]
                    for g in games
                    if g["case"] in win
                },
            )
        else:
            r["per_game"] = {g["case"]: v for g, v in zip(games, vals)}
        out[key] = r
    return dict(
        rates=rates,
        contrasts=out,
        floors=len(floors),
        floor_membership={f: [g["case"] for g in gs] for f, gs in floors.items()},
    )


def bootstrap(games, repeats=10000, seed=130603):
    if not games:
        return {}
    groups = defaultdict(list)
    floors = defaultdict(list)
    vals = [[observed(g, k) for k in MEASURES] for g in games]
    for i, g in enumerate(games):
        groups[g["kind"]].append(i)
        floors[g["floor"]].append(i)
    result = {}
    for mode in ("within_family_games", "floor_cluster_games", "equal_floor_clusters"):
        rng = random.Random(seed)
        draws = [[] for _ in MEASURES]
        floor_ids = sorted(floors)
        if mode == "equal_floor_clusters":
            rows = []
            for f in floor_ids:
                fields = []
                for k in range(len(MEASURES)):
                    xs = [vals[i][k] for i in floors[f] if vals[i][k] is not None]
                    fields.append(sum(xs) / len(xs) if xs else None)
                rows.append(fields)
        else:
            rows = vals
        for _ in range(repeats):
            if mode == "within_family_games":
                indices = [
                    rng.choice(groups[k]) for k in sorted(groups) for _ in groups[k]
                ]
            elif mode == "floor_cluster_games":
                indices = [i for _ in floor_ids for i in floors[rng.choice(floor_ids)]]
            else:
                indices = [rng.randrange(len(floor_ids)) for _ in floor_ids]
            for j in range(len(MEASURES)):
                data = [rows[i][j] for i in indices if rows[i][j] is not None]
                if data:
                    draws[j].append(sum(data) / len(data))
        result[mode] = {key: pct(v) for key, v in zip(MEASURES, draws)}
    return result
