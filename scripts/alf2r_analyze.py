"""Descriptive paired and recovery analysis of the sealed first attempts."""

import re
import time
from collections import Counter, defaultdict
from alf1_metrics import first_difference, snapshot
from alf1_goal_audit import initial_pairs
from analyze_alf0 import dist
from alf2r_common import W2, CASES, P, R, W, events, jsonl, now, read, save, sha
from alf2r_metrics import episode_metrics
from alf2_recovery import checkpoints
from alf2r_run import sealed
from alf2_scores import classify, milestones, paired


def arms():
    return read(P / "asset_freeze.json")["arms"]


def pairs():
    history = read(P / "asset_freeze.json")["route"]
    return (
        [("G", history), ("O", history), ("O", "G")]
        if "G" in arms()
        else [("O", history)]
    )


def audit_goal(c, r, rows):
    path = W2 / "selected/json_2.1.1/train" / r["path"]
    game = read(path)
    raw = path.with_name("initial_state.pddl").read_text(encoding="utf8").lower()
    problem = game["pddl_problem"].lower()
    init, goal = problem.split("(:init", 1)[1].split("(:goal", 1)
    target, receiver = r["path"].split("/")[0].lower().split("-")[1:4:2]
    targets = {o for o, t in initial_pairs(init, "objecttype") if t == target + "type"}
    types = dict(initial_pairs(init, "receptacletype"))
    parent = initial_pairs(init, "inreceptacle")
    places = {obj: {p for o, p in parent if o == obj} for obj in targets}
    requested = (
        {
            o
            for o, v in places.items()
            if any(types.get(p) == receiver + "type" for p in v)
        }
        if r["kind"] != 2
        else set()
    )
    multiple = {o for o, v in places.items() if len(v) > 1}
    pred = {3: "isclean", 4: "ishot", 5: "iscool"}.get(r["kind"])
    goal_preds = set(re.findall(r"\((is[a-z]+)\s+\?", goal))
    if pred and pred not in goal_preds:
        recognized = goal_preds & {
            "isclean",
            "ishot",
            "iscool",
            "iscold",
            "isheated",
            "iscooled",
        }
        assert len(recognized) == 1, (c, goal_preds)
        pred = next(iter(recognized))
    done = (
        {o for o in re.findall(r"\(" + pred + r"\s+([^\s()]+)\)", init) if o in targets}
        if pred
        else set()
    )
    embedded = game["pddl_domain"].lower()
    explicit = {
        r["run"]: r["milestones"]["complete_observed_substeps"]
        for r in rows
        if r["won"] is True
    }
    return dict(
        case=c,
        kind=r["kind"],
        target_instances=len(targets),
        already_at_destination=len(requested),
        target_multiple_parents=len(multiple),
        multiple_and_destination=len(multiple & requested),
        already_processed=len(done),
        target_processing_predicate=pred,
        official_wins_with_observed_steps=explicit,
        flagged=bool(requested or multiple or done or False in explicit.values()),
        initial_fact_source_matches=" ".join(raw.split("(:init", 1)[1].split())
        == " ".join(problem.split("(:init", 1)[1].split()),
        embedded_domain_sha256=sha(game["pddl_domain"].encode()),
        domain_has_pickup_and_place=all(
            s in embedded for s in ("(:action pickupobject", "(inreceptacle")
        ),
        game_sha256=r["game_sha256"],
        initial_sha256=r["initial_sha256"],
    )


def summarize_records(runs, recs, tag):
    xs = [e for e in recs if e["type"] == tag]
    ys = [e for e in xs if not e["censored"]]
    out = dict(
        trajectories=len(runs),
        games_with_segment=sorted({e["case"] for e in xs}),
        games_with_opportunity=sorted({e["case"] for e in ys}),
        segments=len(xs),
        opportunities=len(ys),
        terminal_censored=len(xs) - len(ys),
        strong=sum(e["strong"] is True for e in ys),
        length_distribution=dict(Counter(e["length"] for e in xs)),
        per_run={r["run"]: sum(e["run"] == r["run"] for e in ys) for r in runs},
    )
    for k in (
        "format_valid",
        "different_command",
        "listed",
        "accepted",
        "new_place",
        "new_entities",
        "target_mentioned",
        "new_target_option",
        "target_taken",
    ):
        out[k] = sum(bool(e["next"][k]) for e in ys)
    for k in (
        "new_place_5",
        "new_entity_5",
        "new_target_option_5",
        "target_substep_5",
        "won_5",
        "horizon_censored",
    ):
        out[k] = sum(bool(e[k]) for e in ys)
    return out


def selection(rows):
    by = {r["case"]: r for r in rows}
    selected = []
    for a, b in pairs()[:2]:
        counter = Counter()
        for c in sorted(by):
            row = by[c]
            outcome = classify(row[a], row[b])
            counter[outcome] += 1
            if (
                outcome in ("rescue", "regression")
                or (outcome in ("both_win", "both_fail") and counter[outcome] <= 3)
                or row["initial_anomaly"]
            ):
                selected.append((c, a, b, outcome))
    return selected


def cases(pergame, traces, byrun):
    records = []
    for c, a, b, cat in selection(pergame):
        ra, rb = c + "-" + a, c + "-" + b
        x, y = traces[ra], traces[rb]
        first_raw = first_difference(x, y, lambda e: e["raw_sha256"])
        first_action = first_difference(
            x, y, lambda e: (e["kind"], e["command_sha256"])
        )
        obs = first_difference(x, y, lambda e: e["response_observation_sha256"])
        common = min(
            len(x), len(y), first_raw - 1 if first_raw else 999, obs - 1 if obs else 999
        )
        i = first_action

        def arm_detail(run, es):
            index = snapshot(es[i - 1]) if i and i <= len(es) else None
            near = [snapshot(e) for e in es[max(0, (i or 1) - 3) : (i or 1) + 2]]
            return dict(
                run=run,
                first_action=index,
                local_window=near,
                first_five_after_divergence=[
                    snapshot(e) for e in es[(i or 1) - 1 : (i or 1) + 4]
                ],
                progress=byrun[run]["goal_progress"],
                milestones=byrun[run]["milestones"],
                status=byrun[run]["status"],
                steps=byrun[run]["steps"],
                nothing=byrun[run]["nothing"],
                legal_unchanged=sum(
                    e["listed"] and e["observable_same"] or 0 for e in es
                ),
                purposeful_revisits=sum(e["revisit"] for e in es),
                longest_rejected=byrun[run]["longest_rejected_command"],
            )

        records.append(
            dict(
                case=c,
                from_arm=a,
                to_arm=b,
                category=cat,
                common_ordinary_prefix=common,
                first_raw_difference=first_raw,
                first_action_difference=first_action,
                first_ordinary_reply_difference=obs,
                reset_agrees=byrun[ra]["reset_sha256"] == byrun[rb]["reset_sha256"],
                same_state_at_first_action=bool(
                    i
                    and i <= min(len(x), len(y))
                    and x[i - 1]["before_sha256"] == y[i - 1]["before_sha256"]
                ),
                traces=[arm_detail(ra, x), arm_detail(rb, y)],
            )
        )
    return records


def build():
    assert (P / "main_seal.json").exists()
    if (R / "analysis_stage.json").exists():
        return
    start = now()
    t = time.perf_counter()
    source = sealed()
    mapping = read(W2 / "selected/selected.json")
    labels = defaultdict(dict)
    rows = []
    traces = {}
    recs = []
    for r in source:
        row, es = episode_metrics(r, labels[r["case"]], mapping)
        row["milestones"] = milestones(r["kind"], events(W / "episodes" / r["run"]), es)
        row["first_pickup_censored"] = not row["milestones"]["distinct_targets_taken"]
        row["win_time_censored"] = row["won"] is not True
        row["floor"] = mapping[r["case"]]["floor_cluster"]
        row["asset_sha256"] = r["asset_sha256"]
        row["system_sha256"] = r["system_sha256"]
        rows.append(row)
        traces[r["run"]] = es
        recs.extend(checkpoints(es))
    save(W / "audit/entity-map.json", dict(labels))
    jsonl(R / "task_results.jsonl", rows)
    jsonl(
        R / "behavior_events.redacted.jsonl", [e for es in traces.values() for e in es]
    )
    jsonl(R / "recovery_events.redacted.jsonl", recs)
    by = {r["run"]: r for r in rows}
    audits = {
        c: audit_goal(c, mapping[c], [r for r in rows if r["case"] == c]) for c in CASES
    }
    flagged = [c for c, v in audits.items() if v["flagged"]]
    save(
        R / "goal_audit.json",
        dict(
            cases=audits,
            flagged=flagged,
            scope="all planned games; official outcomes retained",
        ),
    )
    games = []
    for c in CASES:
        item = dict(
            case=c,
            kind=mapping[c]["kind"],
            floor=mapping[c]["floor_cluster"],
            initial_anomaly=c in flagged,
        )
        for a in arms():
            item[a] = by[c + "-" + a]["won"]
        item["statuses"] = {a: by[c + "-" + a]["status"] for a in arms()}
        item["steps"] = {a: by[c + "-" + a]["steps"] for a in arms()}
        item["paired"] = {b + "-" + a: classify(item[a], item[b]) for a, b in pairs()}
        games.append(item)
    jsonl(R / "per_game.jsonl", games)

    def scores(g, bootstrap):
        return {b + "-" + a: paired(g, a, b, bootstrap) for a, b in pairs()}

    def rates(g):
        return {
            a: dict(
                planned=len(g),
                won=sum(r[a] is True for r in g),
                lost=sum(r[a] is False for r in g),
                unknown=sum(r[a] is None for r in g),
                not_started=0,
            )
            for a in arms()
        }

    family = []
    for k in range(1, 7):
        g = [r for r in games if r["kind"] == k]
        family.append(dict(kind=k, rates=rates(g), comparisons=scores(g, False)))
    jsonl(R / "per_family.jsonl", family)
    comparisons = scores(games, True)
    for a, b in pairs():
        both = [r for r in games if r[a] and r[b]]
        comparisons[b + "-" + a]["both_win_step_delta"] = {
            r["case"]: r["steps"][b] - r["steps"][a] for r in both
        }
    save(
        R / "comparison_summary.json",
        dict(
            rates=rates(games),
            comparisons=comparisons,
            without_initial_anomalies=scores(
                [r for r in games if not r["initial_anomaly"]], True
            ),
            layouts=len(set(r["floor"] for r in games)),
            floors_overlap_history=read(P / "inherited_sample.lock.json")[
                "prior_floor_overlap"
            ],
        ),
    )
    behavior = {}
    for a in arms():
        rs = [r for r in rows if r["arm"] == a]
        es = [e for r in rs for e in traces[r["run"]]]
        subset = [e for e in recs if e["run"].endswith("-" + a)]
        behavior[a] = dict(
            by_trigger={
                tag: summarize_records(rs, subset, tag) for tag in ("R1", "R3", "S3")
            },
            goals={
                k: sum(bool(r["milestones"][k]) for r in rs)
                for k in (
                    "distinct_targets_taken",
                    "distinct_processed_after_pickup",
                    "distinct_targets_delivered",
                    "distinct_processed_then_delivered",
                    "lamp_used_while_holding_target",
                    "complete_observed_substeps",
                )
            },
            distinct_two_delivered=sum(
                r["milestones"]["distinct_targets_delivered"] >= 2 for r in rs
            ),
            games_target_mentioned=sum(
                any(e["target_mentioned"] for e in traces[r["run"]]) for r in rs
            ),
            games_target_option=sum(
                any(
                    e["target_pickup_listed_before"] or e["target_pickup_newly_listed"]
                    for e in traces[r["run"]]
                )
                for r in rs
            ),
            accepted_unchanged=sum(
                bool(e["listed"] and not e["nothing"] and e["observable_same"])
                for e in es
            ),
            actions=sum(r["steps"] for r in rs),
            decisions=sum(r["decisions"] for r in rs),
            rejections=sum(r["nothing"] for r in rs),
            format_errors=sum(r["format_errors"] for r in rs),
            stops=sum(r["stops"] for r in rs),
            revisits=sum(e["revisit"] for e in es),
            won_with_rejection=[r["run"] for r in rs if r["won"] and r["nothing"]],
            steps_distribution=dist([r["steps"] for r in rs]),
        )
    save(R / "behavior_summary.json", behavior)
    jsonl(R / "paired_cases.jsonl", cases(games, traces, by))
    save(
        R / "analysis_stage.json",
        dict(
            start=start,
            end=now(),
            wall_s=time.perf_counter() - t,
            official_score_model_requests=0,
        ),
    )


if __name__ == "__main__":
    build()
