"""Locate actual ordinary opportunities in paired trajectories without changing any action."""

from collections import defaultdict
from alf2r_common import P, R, W, digest, jsonl, lines, read, save, sha


def marker(e):
    return dict(
        d=e["d"],
        action=e["action"],
        feedback=e["feedback"],
        new_place=e["new_arrival"],
        new_named=e["newly_named_entities"],
        goal=e["goal_events"],
        won=e["won"],
        receipt=e["event_file_sha256"],
        visible_before=e["prefix_sha256"],
    )


def extra():
    specs = lines(R / "paired_cases.jsonl")
    tasks = {r["run"]: r for r in lines(R / "task_results.jsonl")}
    traces = defaultdict(list)
    triggers = defaultdict(list)
    for x in lines(R / "behavior_events.redacted.jsonl"):
        traces[x["run"]].append(x)
    for x in lines(R / "recovery_events.redacted.jsonl"):
        triggers[x["run"]].append(x)
    route = read(P / "asset_freeze.json")["route"]
    reports = []
    ordinary = {}

    def preceding(run):
        if run not in ordinary:
            ordinary[run] = []
            for e in traces[run]:
                req = read(
                    W / "episodes" / run / "http" / (f"d{e['d']:03}.request.json")
                )
                messages = req["messages"][1:]
                ordinary[run].append(
                    (sha(messages[-1]["content"].encode()), digest(messages))
                )
        return ordinary[run]

    for p in specs:
        c, a, b = p["case"], p["from_arm"], p["to_arm"]
        arms = [a, b]
        xs, ys = [traces[c + "-" + arm] for arm in arms]

        def earliest(es, func):
            return next((marker(e) for e in es if func(e)), None)

        def details(arm, es):
            run = c + "-" + arm
            r = tasks[run]
            cp = triggers[run]
            strong = [q for q in cp if q["type"] in ("R3", "S3") and not q["censored"]]
            recovered = [q for q in cp if not q["censored"] and q["target_substep_5"]]
            return dict(
                run=run,
                won=r["won"],
                steps=r["steps"],
                goal_sequence=[marker(e) for e in es if e["goal_events"]],
                first_new_place=earliest(es, lambda e: e["new_arrival"]),
                first_target_seen=earliest(es, lambda e: e["target_mentioned"]),
                first_refusal=earliest(es, lambda e: e["nothing"]),
                earliest_sustained=strong[0] if strong else None,
                first_rejection_with_goal_within_five=recovered[0]
                if recovered
                else None,
                largest_refused=r["longest_rejected_command"]["length"],
                largest_unchanged=r["longest_unchanged"]["length"],
                format_errors=r["format_errors"],
                targets=r["milestones"],
            )

        natural = []
        for n, (x, y) in enumerate(zip(xs, ys, strict=False)):
            if (
                x["before_sha256"] != y["before_sha256"]
                or x["command_sha256"] == y["command_sha256"]
            ):
                continue
            left_before = xs[n - 1] if n else None
            right_before = ys[n - 1] if n else None
            prev_refusal = bool(
                left_before
                and right_before
                and left_before["nothing"]
                and right_before["nothing"]
            )
            left_h = [marker(e) for e in xs[n : n + 5] if e["goal_events"]]
            right_h = [marker(e) for e in ys[n : n + 5] if e["goal_events"]]
            natural.append(
                dict(
                    d=n + 1,
                    same_ordinary_prefix=n <= p["common_ordinary_prefix"],
                    previous_ordinary_refusal_both=prev_refusal,
                    actions=[marker(x), marker(y)],
                    goals_within_five=[left_h, right_h],
                )
            )
        lx, ly = preceding(c + "-" + a), preceding(c + "-" + b)
        other = []
        for j, y in enumerate(ys):
            for i, x in enumerate(xs):
                if (
                    lx[i][0] == ly[j][0]
                    and lx[i][1] != ly[j][1]
                    and x["command_sha256"] != y["command_sha256"]
                ):
                    other.append((x, y))
        indicative = None
        if other:
            x, y = other[0]
            indicative = dict(
                left=marker(x),
                right=marker(y),
                same_ordinary_observation=True,
                unequal_ordinary_prefix=True,
                same_complete_state=x["before_sha256"] == y["before_sha256"],
            )
        reports.append(
            dict(
                case=c,
                comparison=b + "-" + a,
                category=p["category"],
                shared_ordinary_prefix=p["common_ordinary_prefix"],
                first_action=p["first_action_difference"],
                first_pair=[z["first_action"] for z in p["traces"]],
                first_different_ordinary_return=p["first_ordinary_reply_difference"],
                sides=[details(a, xs), details(b, ys)],
                aligned_same_state_different_action=natural,
                matching_last_observation_but_different_history_count=len(other),
                earliest_other_history_comparison=indicative,
                source="official sealed actor replies; state equality checked separately from ordinary-prefix equality",
            )
        )
    jsonl(R / "paired_evidence.jsonl", reports)
    audit = read(R / "goal_audit.json")
    summary = {}
    for arm in read(P / "asset_freeze.json")["arms"]:
        rows = [r for r in tasks.values() if r["arm"] == arm]
        summary[arm] = dict(
            first_pickup={
                r["case"]: r["milestones"]["first_decisions"].get("target_pickup")
                for r in rows
            },
            first_win={r["case"]: r["decisions"] if r["won"] else None for r in rows},
            explicit_steps_by_kind={
                str(k): sum(
                    r["milestones"]["complete_observed_substeps"]
                    for r in rows
                    if r["kind"] == k
                )
                for k in range(1, 7)
            },
            total_confirmed_substeps={
                k: sum(r["milestones"][k] for r in rows)
                for k in (
                    "distinct_targets_taken",
                    "distinct_processed_after_pickup",
                    "distinct_targets_delivered",
                    "distinct_processed_then_delivered",
                )
            },
        )
    save(
        R / "goal_timing.json",
        dict(
            by_arm=summary,
            censoring="Null first-pickup or win time means no observed event before the end of the trajectory.",
            flagged_initial=audit["flagged"],
        ),
    )


if __name__ == "__main__":
    extra()
