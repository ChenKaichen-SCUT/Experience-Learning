"""Pre-registered rules for the two bounded diagnostics. Reads only sealed run receipts."""

from collections import defaultdict

from alf0_actor import advance, initial
from alf1_common import CASES, FAILS, W, digest, events, kind, read
from analyze_alf0 import feedback, surface


def refused(event):
    return (
        event["kind"] == "action"
        and event["admissible_before"] is False
        and event["after"]["observation"].strip() == "Nothing happens."
    )


def menu_eligible(dispatched, rejected):
    return dispatched > 0 and rejected >= 10 and 5 * rejected >= 2 * dispatched


def select_menu(rows):
    candidates = defaultdict(list)
    for r in sorted(rows, key=lambda v: (v["case"], v["repeat"])):
        if r["status"] in FAILS and menu_eligible(r["steps"], r["rejected"]):
            candidates[r["case"]].append(r["run"])
    pool = {
        k: [c for c in CASES if kind(c) == k and c in candidates] for k in range(1, 7)
    }
    rr = [v[i] for i in range(5) for v in pool.values() if i < len(v)]
    info = dict(
        eligible=dict(candidates), failure_games=[], control=None, decision="closed"
    )
    if len(rr) < 3 or len({kind(c) for c in rr}) < 2:
        return info
    targets = rr[:3]
    wins = sorted({r["case"] for r in rows if r["status"] == "won"} - set(targets))
    if not wins:
        return {**info, "decision": "no_success_control"}
    control = next((c for c in wins if kind(c) in {kind(x) for x in targets}), wins[0])
    return {**info, "decision": "open", "failure_games": targets, "control": control}


def target_name(case):
    # Researcher-only task identity in the original train path. Never passed to a model.
    row = read(W / "selected/selected.json")[case]
    return row["path"].split("/")[0].split("-")[1].lower()


def target_transition(e, target):
    import re

    if e["kind"] != "action" or e["admissible_before"] is not True:
        return False
    ob = e["after"]["observation"].lower()
    return e["after"]["won"] or (
        feedback(ob) in {"take", "place", "clean", "heat", "cool"}
        and re.search(r"\b" + re.escape(target) + r"\s+\d+\b", ob) is not None
    )


def prefix_candidate(case, success, failure):
    """First different dispatched command; reject visible-history or world disagreement."""
    es, ef = events(success), events(failure)
    obs = read(W / "episodes" / success / "reset.json")
    if obs != read(W / "episodes" / failure / "reset.json"):
        return None
    wire = initial(obs)
    target = target_name(case)
    for a, b in zip(es, ef):
        if (
            a["prefix_sha256"] != b["prefix_sha256"]
            or digest(wire) != a["prefix_sha256"]
        ):
            return None
        if not a["before_sha256"] == b["before_sha256"] == digest(obs):
            return None
        if (a["kind"], a["command"]) != (b["kind"], b["command"]):
            if a["kind"] != "action" or b["kind"] != "action":
                return None
            reasons = []
            if refused(a) != refused(b):
                reasons.append("one_command_refused")
            if (surface(a["after"]) == surface(obs)) != (
                surface(b["after"]) == surface(obs)
            ):
                reasons.append("one_observable_surface_unchanged")
            if target_transition(a, target) != target_transition(b, target):
                reasons.append("different_attested_target_transition")

            # Navigating different locations counts only if one newly exposes target availability.
            def new_take(state):
                return {
                    c
                    for c in state["admissible"]
                    if c.startswith("take " + target + " ")
                }

            if bool(new_take(a["after"]) - new_take(obs)) != bool(
                new_take(b["after"]) - new_take(obs)
            ):
                reasons.append("one_new_target_pickup_opportunity")
            if not reasons:
                return None
            return dict(
                case=case,
                success=success,
                failure=failure,
                decision=a["decision"],
                prefix_length=a["decision"] - 1,
                prior_steps=a["steps"] - 1,
                prefix_sha256=digest(wire),
                before_sha256=digest(obs),
                success_event=digest(a),
                failure_event=digest(b),
                reasons=reasons,
            )
        if a["raw"] != b["raw"] or a["after"] != b["after"]:
            return None
        obs = a["after"]
        wire = advance(wire, a["raw"], a["kind"], obs)
    return None


def diagnostic_selection(rows):
    menu = select_menu(rows)
    queue = []
    if menu["decision"] == "open":
        for i, c in enumerate([*menu["failure_games"], menu["control"]]):
            for arm in ("Free", "Menu") if i % 2 == 0 else ("Menu", "Free"):
                queue.append(
                    dict(
                        run=f"{c}-menu-{arm.lower()}",
                        case=c,
                        kind=kind(c),
                        phase="menu",
                        arm=arm,
                        repeat=None,
                        namespace="menu|" + c,
                    )
                )
    prefixes = []
    checked = []
    for c in CASES:
        wins = sorted(
            (r for r in rows if r["case"] == c and r["status"] == "won"),
            key=lambda r: (r["decisions"], r["steps"], r["repeat"]),
        )
        losses = sorted(
            (r for r in rows if r["case"] == c and r["status"] in FAILS),
            key=lambda r: r["repeat"],
        )
        if not wins or not losses:
            continue
        found = None
        for s in wins:
            for f in losses:
                found = prefix_candidate(c, s["run"], f["run"])
                checked.append(
                    dict(
                        case=c,
                        success=s["run"],
                        failure=f["run"],
                        qualified=bool(found),
                    )
                )
                if found:
                    break
            if found:
                break
        if found and len(prefixes) < 2:
            prefixes.append(found)
            for arm in ("A", "B"):
                queue.append(
                    dict(
                        run=f"{c}-prefix-{arm.lower()}",
                        case=c,
                        kind=kind(c),
                        phase="prefix",
                        arm=arm,
                        repeat=None,
                        namespace="prefix|" + c,
                        forced_through=found["decision"],
                        source=found["failure" if arm == "A" else "success"],
                    )
                )
    return dict(menu=menu, prefixes=prefixes, prefix_screening=checked, queue=queue)
