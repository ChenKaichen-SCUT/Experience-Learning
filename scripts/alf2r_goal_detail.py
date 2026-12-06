"""Post-seal evidence for alternate lamp order, instance accounting and literal command refusals."""

import re
from alf2r_common import CASES, P, R, W, W2, events, filehash, lines, read, save, sha


def reference(run, e):
    return {
        "d": e["decision"],
        "receipt": filehash(W / "episodes" / run / f"d{e['decision']:03}.event.json"),
        "won": e["after"]["won"],
        "done": e["after"]["done"],
        "score": e["after"]["score"],
    }


def main():
    assert (P / "main_seal.json").is_file() and (
        R / "replay_verification.json"
    ).is_file()
    games = lines(R / "per_game.jsonl")
    initial = read(R / "goal_audit.json")
    case = "C05"
    game = read(
        W2
        / "selected/json_2.1.1/train"
        / read(W2 / "selected/selected.json")[case]["path"]
    )
    goal = game["pddl_problem"].lower().split("(:goal", 1)[1]
    predicates = [
        "(istoggled ?ot)",
        "(receptacleatlocation ?r ?l)",
        "(atlocation ?a ?l)",
        "(inreceptacle ?ot ?r)",
        "(holds ?a ?o)",
    ]
    assert all(p in goal for p in predicates)
    assert not any(p in goal for p in ("(before ", "(after ", "(then "))
    run = case + "-T"
    es = events(W / "episodes" / run)
    lamp, take, return_action = es[5], es[17], es[18]
    light = re.fullmatch(r"use (.+)", lamp["command"])[1]
    assert lamp["after"]["observation"] == "You turn on the " + light + "."
    assert re.match(r"You pick up the ", take["after"]["observation"])
    place = re.fullmatch(r"go to (.+)", return_action["command"])[1]
    assert return_action["after"]["observation"].startswith(
        "You arrive at " + place + "."
    )
    assert light in return_action["after"]["observation"].split(".", 1)[1]
    assert (
        not any(e["after"]["won"] for e in es[:-1])
        and es[-1]["after"]["won"]
        and es[-1]["after"]["done"]
    )
    assert es[-1]["after"]["score"] > 0
    start_flags = sorted(
        c
        for c, r in initial["cases"].items()
        if r["already_at_destination"]
        or r["target_multiple_parents"]
        or r["already_processed"]
    )
    subsets = {}
    for key, excluded in (
        ("all", []),
        ("preregistered_composite", initial["flagged"]),
        ("exploratory_initial_facts_only", start_flags),
    ):
        gs = [g for g in games if g["case"] not in excluded]
        subsets[key] = {
            "excluded": excluded,
            "games": len(gs),
            "wins": {a: sum(g[a] is True for g in gs) for a in "OGT"},
            "history_vs": {
                ref: {
                    "rescues": [g["case"] for g in gs if not g[ref] and g["T"]],
                    "regressions": [g["case"] for g in gs if g[ref] and not g["T"]],
                }
                for ref in "OG"
            },
        }
    literal = {}
    for arm in "OGT":
        count = {
            c: sum(
                e["kind"] == "action"
                and e["command"] == "look around"
                and e["after"]["observation"] == "Nothing happens."
                for e in events(W / "episodes" / (c + "-" + arm))
            )
            for c in CASES
        }
        literal[arm] = {
            "events": sum(count.values()),
            "games": sum(n > 0 for n in count.values()),
            "per_game": count,
        }
    # Compare physical instances at the same receptacle via explicit confirmed placement replies.
    case24 = {}
    for arm in "GT":
        run24 = "C24-" + arm
        sel = read(W2 / "selected/selected.json")["C24"]
        _, obj, _, dest, *_ = sel["path"].split("/")[0].lower().split("-")
        placed = []
        object_ids = {}
        location_ids = {}
        for e in events(W / "episodes" / run24):
            m = re.fullmatch(
                r"You move the ("
                + re.escape(obj)
                + r" \d+) to the ("
                + re.escape(dest)
                + r" \d+)\.",
                e["after"]["observation"],
            )
            if (
                m
                and e["kind"] == "action"
                and e["command"] == "move " + m[1] + " to " + m[2]
            ):
                object_ids.setdefault(m[1], len(object_ids) + 1)
                location_ids.setdefault(m[2], len(location_ids) + 1)
                placed.append(
                    {
                        **reference(run24, e),
                        "within_run_object": object_ids[m[1]],
                        "within_run_receptacle": location_ids[m[2]],
                    }
                )
        assert placed and len(location_ids) == 1
        case24[arm] = {"deliveries": placed, "distinct_objects": len(object_ids)}
    assert case24["G"]["distinct_objects"] == 2 and case24["T"]["distinct_objects"] == 1
    save(
        R / "goal_order_sensitivity.json",
        {
            "status": "post-seal descriptive audit; no actor exposure and no changes to official outcomes or frozen markers",
            "C05": {
                "goal_sha256": sha(goal.encode()),
                "ordinary_effects_confirmed": [
                    "lamp on",
                    "target taken",
                    "arrived where the same lit lamp is present",
                ],
                "anchors": [reference(run, e) for e in (lamp, take, return_action)],
                "official_goal": "holds target and at the location containing a toggled lamp; no ordering clause",
                "initial_flags": {
                    k: initial["cases"][case][k]
                    for k in (
                        "already_at_destination",
                        "target_multiple_parents",
                        "already_processed",
                    )
                },
            },
            "C24": case24,
            "sensitivity": subsets,
            "literal_look_around_refused": literal,
        },
    )


if __name__ == "__main__":
    main()
