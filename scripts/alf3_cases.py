"""Paired, redacted evidence for discordances, protections, controls and initial anomalies."""

from collections import defaultdict
from alf2_scores import classify
from alf3_common import P, R, W, digest, lines, jsonl, read
from alf3_object_audit import alias
from alf3_stats import PAIRS


def selection(gs, aud):
    take = set()
    for key, (a, b) in PAIRS.items():
        for g in gs:
            if g[a] is not None and g[b] is not None and g[a] != g[b]:
                take.add((g["case"], key))
    for flag in (True, False):
        take.update(
            (g["case"], "ST-S")
            for g in [x for x in gs if x["S"] is flag and x["ST"] is flag][:3]
        )
    for c in aud["initial_flags"] + list(
        {n.split("-")[0] for n in aud["metric_mismatches"]}
    ):
        take.add((c, "ST-S"))
    return sorted(take)


def abbreviated(state, labels):
    if state is None:
        return None
    fields = state["fields"]

    def name(v):
        return (
            alias(v, labels)
            if v not in (None, "empty", "middle of the room", "unknown", "held")
            else v
        )

    def value(v):
        return [name(v[0]), v[1]] if v else None

    return dict(
        goal_source=0,
        goal_sha256=digest(fields["goal"]),
        quantity=fields["goal"]["quantity"],
        treatment=fields["goal"]["treatment"],
        target_type_known=bool(fields["goal"]["target"]),
        holding=value(fields["holding"]),
        location=value(fields["location"]),
        targets={
            name(obj): [seen, value(pos)]
            for obj, (seen, pos) in fields["targets"].items()
        },
        placements={name(obj): value(v) for obj, v in fields["placements"].items()},
        treatments=[[name(o), op, d] for o, op, d in fields["treatments"]],
        lamps={
            name(o): [status, value(pos), d]
            for o, (status, pos, d) in fields["lamps"].items()
        },
        last_feedback_class=fields["feedback"][0],
        last_feedback_decision=fields["feedback"][2],
        source_decisions=sorted(map(int, state["sources"])),
    )


def build():
    assert (P / "main_seal.json").exists()
    games = lines(R / "per_game.jsonl")
    aud = read(R / "goal_audit.json")
    by = {g["case"]: g for g in games}
    labels = read(W / "audit/labels.json")
    task = {r["run"]: r for r in lines(R / "task_results.jsonl")}
    tr = defaultdict(list)
    obj = defaultdict(list)
    states = {}
    out = []
    for e in lines(R / "behavior_events.redacted.jsonl"):
        tr[e["run"]].append(e)
    for e in lines(R / "object_events.redacted.jsonl"):
        obj[e["run"]].append(e)
    strong = defaultdict(list)
    for c in lines(R / "recovery_events.redacted.jsonl"):
        if c["type"] in ("R3", "S3"):
            strong[c["run"]].append(c)
    mapping = read(W / "selected/selected.json")
    for c, k in selection(games, aud):
        a, b = PAIRS[k]
        left, right = c + "-" + a, c + "-" + b
        xs, ys = tr[left], tr[right]

        def anchor(run, idx):
            if idx < 0 or idx >= len(tr[run]):
                return None
            e = tr[run][idx]
            o = obj[run][idx]
            path = W / "episodes" / run / f"d{idx + 1:03}.state.json"
            key = (run, idx)
            if key not in states:
                states[key] = (
                    abbreviated(read(path), labels[c]) if e["state_sha256"] else None
                )
            return dict(
                d=idx + 1,
                action=e["action"],
                feedback=e["feedback"],
                object_events=o["events"],
                acted_on=o["confirmed_obj"],
                receipt=e["event_file_sha256"],
                ordinary_prefix=e["ordinary_prefix_sha256"],
                full_before=e["before_sha256"],
                ordinary_return=e["response_observation_sha256"],
                goal_next_five=[
                    dict(d=v["d"], events=v["events"], receipt=v["receipt"])
                    for v in obj[run][idx : idx + 5]
                    if set(v["events"]) - {"new_location", "new_target_mentioned"}
                ],
                old_unseen_rejected=o["old_unseen_rejected"],
                pre_action_state=states[key],
                state_sha256=e["state_sha256"],
                current_at_destination=o["current_distinct_at_destination"],
            )

        n = 0
        for x, y in zip(xs, ys):
            if (x["raw_sha256"], x["after_sha256"], x["kind"]) != (
                y["raw_sha256"],
                y["after_sha256"],
                y["kind"],
            ):
                break
            n += 1
        first = next(
            (
                i
                for i, (x, y) in enumerate(zip(xs, ys))
                if (x["command_sha256"], x["kind"]) != (y["command_sha256"], y["kind"])
            ),
            min(len(xs), len(ys)) if len(xs) != len(ys) else None,
        )
        resp = next(
            (
                (i, j)
                for j, y in enumerate(ys)
                for i, x in enumerate(xs)
                if x["before_sha256"] == y["before_sha256"]
                and x["ordinary_prefix_sha256"] != y["ordinary_prefix_sha256"]
                and (x["kind"], x["command_sha256"]) != (y["kind"], y["command_sha256"])
            ),
            None,
        )

        def side(run):
            os = obj[run]
            r = task[run]
            important = set()
            for tag in (
                "target_pickup",
                "target_treatment",
                "treated_instance_delivery",
                "first_delivery_of_instance",
                "same_instance_redelivery",
                "pickup_after_delivery",
                "wrong_pickup",
                "wrong_treatment",
                "wrong_delivery",
                "official_win",
            ):
                i = next((i for i, o in enumerate(os) if tag in o["events"]), None)
                if i is not None:
                    important.add(i)
            if strong[run]:
                important.add(strong[run][0]["at"] - 1)
            for cond in (lambda o: o["old_unseen_rejected"], lambda o: o["rejected"]):
                i = next((i for i, o in enumerate(os) if cond(o)), None)
                if i is not None:
                    important.add(i)
            return dict(
                run=run,
                won=r["won"],
                status=r["status"],
                steps=r["steps"],
                decisions=r["decisions"],
                positive_goal=r["first_confirmed"],
                wrong_counts={
                    k: v
                    for k, v in r["goal_object_counts"].items()
                    if k.startswith("wrong")
                },
                old_unseen=r["unobserved_old_numbered_rejections"],
                state_count=r["final_distinct_at_destination"],
                anchors=[anchor(run, i) for i in sorted(important)],
                strong=[
                    {k: z[k] for k in ("type", "at", "length", "target_substep_5")}
                    for z in strong[run]
                ],
                no_refusal_win=r["won_without_refusal"],
            )

        target, dest = mapping[c]["path"].split("/")[0].lower().split("-")[1:4:2]
        out.append(
            dict(
                case=c,
                pair=k,
                category=classify(by[c][a], by[c][b]),
                kind=by[c]["kind"],
                floor=by[c]["floor"],
                goal_roles_sha256=digest([target, dest]),
                initial_anomaly=by[c]["initial_anomaly"],
                metric_mismatch=aud["cases"][c]["metric_mismatch"],
                ordinary_prefix_decisions=n,
                first_action_d=None if first is None else first + 1,
                first_pair=[anchor(run, first) for run in (left, right)]
                if first is not None
                else None,
                same_full_reply_different_history_first=None
                if resp is None
                else [anchor(left, resp[0]), anchor(right, resp[1])],
                sides=[side(left), side(right)],
            )
        )
    jsonl(R / "paired_evidence.jsonl", out)


if __name__ == "__main__":
    build()
