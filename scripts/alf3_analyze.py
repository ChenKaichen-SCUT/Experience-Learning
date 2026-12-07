"""Sealed formal outcomes and independent goal, instance, refusal and safety-of-transfer audits."""

import time
from collections import Counter, defaultdict
from statistics import median
from unittest.mock import patch
from alf0_actor import FORMAT
from alf2_recovery import checkpoints
from alf2_scores import milestones
from alf2r_analyze import audit_goal, summarize_records
from alf2r_metrics import episode_metrics
from alf3_common import (
    ARMS,
    CASES,
    P,
    R,
    W,
    events,
    filehash,
    jsonl,
    now,
    read,
    save,
    schedule,
)
from alf3_object_audit import Ledger, past_numbered_commands
from alf3_goal_evidence import GoalEvidence
from alf3_stats import bootstrap, describe


def build():
    main = read(P / "main_seal.json")["files"]
    if (R / "analysis_stage.json").exists():
        return
    start = time.perf_counter()
    startutc = now()
    mapping = read(W / "selected/selected.json")
    old = past_numbered_commands()
    labels = defaultdict(dict)
    rows = []
    traces = []
    episodes = []
    all_refusals = []
    episode_object = []
    all_claims = 0
    errors = []
    omissions = []
    scov = Counter()
    for s in schedule():
        run = s["run"]
        case = s["case"]
        arm = s["arm"]
        f = W / "episodes" / run
        assert main[run] == filehash(f / "result.json")
        res = read(f / "result.json")
        base = read(f / "reset.json")
        raw = events(f)
        with patch("alf2r_metrics.W", W):
            row, es = episode_metrics(res, labels[case], mapping)
        goal = mapping[case]["path"].split("/")[0].lower().split("-")[1:4:2]
        kind = s["kind"]
        ledger = Ledger(base, kind, tuple(goal), labels[case], old)
        facts = GoalEvidence(*goal, kind)
        obs = [base["observation"]]
        new_durations = []
        new_tokens = []
        for x, e in zip(raw, es, strict=True):
            d = e["d"]
            e.update(
                ordinary_prefix_sha256=x["ordinary_prefix_sha256"],
                state_sha256=x["state_sha256"],
                state_tokens=x["state_tokens"],
                system_sha256=x["system_sha256"],
            )
            if arm in ("S", "ST"):
                state = read(f / (x["id"] + ".state.json"))
                n, err, missing = ledger.check_online(state, obs, d)
                all_claims += n
                scov["records"] += 1
                fs = state["fields"]
                scov["parsed_goal"] += bool(fs["goal"]["target"])
                for k in (
                    "holding",
                    "location",
                    "targets",
                    "placements",
                    "treatments",
                    "lamps",
                ):
                    scov[k + "_known"] += bool(fs[k])
                if err:
                    errors.append(
                        dict(run=run, d=d, fields=err, receipt=e["event_file_sha256"])
                    )
                if missing:
                    omissions.append(dict(run=run, d=d, fields=missing))
            ob = ledger.apply(e, x["after"], x["command"], x["kind"])
            ob.update(facts.visit(ledger, x, ob))
            ob["run"] = run
            new_tokens.append(x["state_tokens"])
            new_durations.append(x["state_prepare_write_s"] + x["state_tokenize_s"])
            obs.append(
                x["after"]["observation"]
                if x["kind"] == "action"
                else FORMAT
                if x["kind"] == "format"
                else ""
            )
        rowscope = ledger.history
        summary = Counter(tag for o in rowscope for tag in o["events"])
        row["milestones"] = milestones(kind, raw, es)
        row.update(
            floor=mapping[case]["floor_cluster"],
            system_sha256=res["system_sha256"],
            state_tokens=sum(new_tokens),
            max_state_tokens=max(new_tokens, default=0),
            state_prepare_tokenization_s=sum(new_durations),
            outcome_source="official",
            goal_object_counts=dict(summary),
            observed_final_goal=facts.confirmed,
            placement_actions_only_goal=ledger.confirmed_goal(),
            prior_numbered_matches=len(ledger.exact),
            unobserved_old_numbered_rejections=sum(
                o["old_unseen_rejected"] for o in rowscope
            ),
            final_distinct_at_destination=rowscope[-1][
                "current_distinct_at_destination"
            ],
            max_same_receptacle_at_end=rowscope[-1]["max_same_receptacle"],
            final_observed_distinct_at_destination=rowscope[-1][
                "observed_distinct_at_destination"
            ],
            final_observed_max_in_same_receptacle=rowscope[-1][
                "observed_max_in_same_receptacle"
            ],
            source_result_sha256=main[run],
        )
        if (
            kind == 2
            and row["won"]
            and not row["milestones"]["complete_observed_substeps"]
            and row["observed_final_goal"]
        ):
            row["alternate_lamp_order"] = True
        else:
            row["alternate_lamp_order"] = False
        row["won_without_refusal"] = row["won"] and all(not e["nothing"] for e in es)
        row["first_confirmed"] = {
            k: next((o["d"] for o in rowscope if k in o["events"]), None)
            for k in (
                "target_pickup",
                "target_treatment",
                "target_delivery",
                "treated_instance_delivery",
                "official_win",
            )
        }
        episode_object.append(
            dict(
                run=run,
                kind=kind,
                **{
                    k: row[k]
                    for k in (
                        "goal_object_counts",
                        "first_confirmed",
                        "prior_numbered_matches",
                        "unobserved_old_numbered_rejections",
                        "final_distinct_at_destination",
                        "max_same_receptacle_at_end",
                        "final_observed_distinct_at_destination",
                        "final_observed_max_in_same_receptacle",
                        "placement_actions_only_goal",
                        "observed_final_goal",
                        "alternate_lamp_order",
                    )
                },
                old_matches=ledger.exact,
            )
        )
        cps = checkpoints(es)
        for trigger in cps:
            idx = trigger["at"]
            future = rowscope[idx : idx + 5]
            nxt = future[0] if future else {}
            tags = nxt.get("events", [])
            trigger.update(
                next_observed_operands=nxt.get(
                    "uses_only_previously_observed_operands"
                ),
                next_audit_events=tags,
                next_new_target=bool(nxt.get("fresh_target_count")),
                next_confirmed_goal=any(
                    t in tags
                    for t in (
                        "target_pickup",
                        "target_treatment",
                        "first_delivery_of_instance",
                        "treated_instance_delivery",
                    )
                ),
                new_confirmed_progress_5=any(
                    o["new_confirmed_progress"] for o in future
                ),
                wrong_object_5=any(
                    any(
                        t in o["events"]
                        for t in ("wrong_pickup", "wrong_delivery", "wrong_treatment")
                    )
                    for o in future
                ),
                first_delivery_or_correct_treatment_5=any(
                    any(
                        t in o["events"]
                        for t in (
                            "first_delivery_of_instance",
                            "target_treatment",
                            "treated_instance_delivery",
                        )
                    )
                    for o in future
                ),
            )
        all_refusals.extend(cps)
        rows.append(row)
        traces.extend(es)
        episodes.extend(rowscope)
    jsonl(R / "task_results.jsonl", rows)
    jsonl(R / "behavior_events.redacted.jsonl", traces)
    jsonl(R / "object_events.redacted.jsonl", episodes)
    jsonl(R / "recovery_events.redacted.jsonl", all_refusals)
    save(W / "audit/labels.json", dict(labels))
    save(
        R / "online_state_validation.json",
        dict(
            checked_fields_and_source_bindings=all_claims,
            coverage=dict(scov),
            errors=errors,
            missing_detectable=omissions,
            scope="separate receipt/metadata logic after sealing; missing and unconfirmed are distinct, not a full hidden-state estimate",
        ),
    )
    by = {r["run"]: r for r in rows}
    goals = {}
    for c in CASES:
        with patch("alf2r_analyze.W2", W):
            obj = audit_goal(c, mapping[c], [r for r in rows if r["case"] == c])
        obj["initial_fact_anomaly"] = bool(
            obj["already_at_destination"]
            or obj["target_multiple_parents"]
            or obj["already_processed"]
        )
        obj["metric_mismatch"] = [
            r["run"]
            for r in rows
            if r["case"] == c
            and r["won"]
            and not r["milestones"]["complete_observed_substeps"]
        ]
        obj["official_win_without_complete_ordinary_evidence"] = [
            r["run"]
            for r in rows
            if r["case"] == c and r["won"] and not r["observed_final_goal"]
        ]
        obj["legacy_composite_flag"] = obj.pop("flagged")
        goals[c] = obj
    save(
        R / "goal_audit.json",
        dict(
            cases=goals,
            initial_flags=[c for c, v in goals.items() if v["initial_fact_anomaly"]],
            metric_mismatches=[n for g in goals.values() for n in g["metric_mismatch"]],
            scope="all games after sealing; only initial facts excluded in sensitivity",
        ),
    )
    games = []
    for c in CASES:
        g = dict(
            case=c,
            kind=mapping[c]["kind"],
            floor=mapping[c]["floor_cluster"],
            initial_anomaly=goals[c]["initial_fact_anomaly"],
        )
        g.update({a: by[c + "-" + a]["won"] for a in ARMS})
        g["statuses"] = {a: by[c + "-" + a]["status"] for a in ARMS}
        g["steps"] = {a: by[c + "-" + a]["steps"] for a in ARMS}
        games.append(g)
    jsonl(R / "per_game.jsonl", games)
    jsonl(
        R / "per_family.jsonl",
        [
            dict(kind=k, **describe([g for g in games if g["kind"] == k]))
            for k in range(1, 7)
        ],
    )
    counts = Counter(g["floor"] for g in games)
    oldfloors = set(read(P / "exposure_audit.json")["known_floor_hashes"])
    out = describe(games)
    out["bootstrap95"] = bootstrap(games)
    out["draws"] = 10000
    out["bootstrap_seed"] = 130603
    out["sensitivity"] = {
        k: describe(sub)
        for k, sub in {
            "initial_facts_excluded": [g for g in games if not g["initial_anomaly"]],
            "only_historically_new_floors": [
                g for g in games if g["floor"] not in oldfloors
            ],
            "only_singleton_floors": [g for g in games if counts[g["floor"]] == 1],
        }.items()
    }
    save(R / "comparison_summary.json", out)
    rr = {r["run"]: r for r in rows}
    byarm = {}
    obmetrics = {}
    for a in ARMS:
        rs = [r for r in rows if r["arm"] == a]
        cs = [c for c in all_refusals if rr[c["run"]]["arm"] == a]
        tags = sorted(
            {k for r in rows for k in r["goal_object_counts"]}
            | {
                "same_instance_redelivery",
                "wrong_pickup",
                "wrong_delivery",
                "wrong_treatment",
                "pickup_after_delivery",
                "target_treatment",
                "treated_instance_delivery",
            }
        )
        obmetrics[a] = {
            tag: dict(
                events=sum(r["goal_object_counts"].get(tag, 0) for r in rs),
                games=sum(bool(r["goal_object_counts"].get(tag, 0)) for r in rs),
            )
            for tag in tags
        }
        stats = {}
        for k in ("R1", "R3", "S3"):
            stats[k] = summarize_records(rs, cs, k)
            selected = [e for e in cs if e["type"] == k and not e["censored"]]
            stats[k]["wrong_object_5"] = sum(e["wrong_object_5"] for e in selected)
            stats[k]["new_confirmed_progress_5"] = sum(
                e["new_confirmed_progress_5"] for e in selected
            )
            stats[k]["first_delivery_or_correct_treatment_5"] = sum(
                e["first_delivery_or_correct_treatment_5"] for e in selected
            )
        first = {}
        for k in (
            "target_pickup",
            "target_treatment",
            "target_delivery",
            "official_win",
        ):
            vals = [
                r["first_confirmed"][k]
                for r in rs
                if r["first_confirmed"][k] is not None
            ]
            first[k] = dict(
                games=len(vals),
                censored=len(rs) - len(vals),
                conditional_median=median(vals) if vals else None,
            )
        byarm[a] = dict(
            by_trigger=stats,
            planned=len(rs),
            first=first,
            actions=sum(r["steps"] for r in rs),
            decisions=sum(r["decisions"] for r in rs),
            won_without_refusal=[r["case"] for r in rs if r["won_without_refusal"]],
            old_numbered_matches=sum(r["prior_numbered_matches"] for r in rs),
            old_numbered_games=sum(bool(r["prior_numbered_matches"]) for r in rs),
            old_unseen_rejections=sum(
                r["unobserved_old_numbered_rejections"] for r in rs
            ),
            old_unseen_games=[
                r["case"] for r in rs if r["unobserved_old_numbered_rejections"]
            ],
        )
    save(
        R / "goal_state_metrics.json",
        dict(
            by_arm=obmetrics,
            per_run=episode_object,
            scope="positively acknowledged operations and last confirmed same-container relations; non-target actions can serve legitimate intermediate purposes",
        ),
    )
    save(R / "behavior_summary.json", byarm)
    save(
        R / "analysis_stage.json",
        dict(
            utc=now(),
            start_utc=startutc,
            wall_s=time.perf_counter() - start,
            scorer="official won with score and done",
            scoring_model_calls=0,
        ),
    )


if __name__ == "__main__":
    build()
