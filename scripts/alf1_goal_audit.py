"""Post-seal audit of initial containment and the one observed clean-only win. No environment/model step."""

import re
from alf1_common import R, W, events, read, save, sha
from alf1_run import sealed


def initial_pairs(problem, predicate):
    return re.findall(r"\(" + predicate + r"\s+([^\s()]+)\s+([^\s()]+)\s*\)", problem)


def audit():
    main = sealed("main_seal")
    selected = read(W / "selected/selected.json")
    flagged = {}
    per_case = {}
    for c, r in selected.items():
        game = read(W / "selected/json_2.1.1/train" / r["path"])
        problem = game["pddl_problem"].lower()
        init, goal = problem.split("(:init", 1)[1].split("(:goal", 1)
        target, receiver = r["path"].split("/")[0].lower().split("-")[1:4:2]
        targets = {
            obj for obj, t in initial_pairs(init, "objecttype") if t == target + "type"
        }
        receptacles = dict(initial_pairs(init, "receptacletype"))
        inside = initial_pairs(init, "inreceptacle")
        parents = {
            obj: {place for item, place in inside if item == obj} for obj in targets
        }
        flagged_targets = {
            obj: places
            for obj, places in parents.items()
            if len(places) >= 2
            and any(receptacles[p] == receiver + "type" for p in places)
        }
        per_case[c] = dict(
            kind=r["kind"],
            game_sha256=r["game_sha256"],
            target_instances=len(targets),
            target_instances_with_multiple_parents=sum(
                len(ss) >= 2 for ss in parents.values()
            ),
            multi_parent_targets_already_in_requested_destination=len(flagged_targets),
            official_wins=sum(x["case"] == c and x["status"] == "won" for x in main),
        )
        if flagged_targets:
            flagged[c] = len(flagged_targets)
        if c != "B13":
            continue
        run = "B13-r1"
        trace = events(run)
        take = trace[12]
        final = trace[-1]
        assert (
            len(targets) == len(flagged_targets) == 1
            and len(next(iter(flagged_targets.values()))) == 2
        )
        source = take["command"].split(" from ")[1].rsplit(" ", 1)[0].lower()
        assert source != receiver and {
            receptacles[p] for p in next(iter(flagged_targets.values()))
        } == {source + "type", receiver + "type"}
        assert take["command"].startswith("take " + target + " ") and take["after"][
            "observation"
        ].startswith("You pick up")
        assert final["command"].startswith("clean " + target + " ") and final["after"][
            "observation"
        ].startswith("You clean")
        assert (
            final["after"]["won"]
            and final["after"]["done"]
            and final["after"]["score"] == 1
        )
        places = sum(
            bool(e["command"] and e["command"].startswith(("move ", "put ")))
            for e in trace
        )
        assert places == 0 and re.search(r"\(isclean\s+[^?)]+\)", init) is None
        assert "(isclean ?o)" in goal and "(inreceptacle ?o ?r)" in goal
        domain = re.sub(r";[^\n]*", "", game["pddl_domain"].lower())
        pickup = (
            domain.split("(:action pickupobject", 1)[1]
            .split("(:action", 1)[0]
            .split(":effect", 1)[1]
        )
        clean = (
            domain.split("(:action cleanobject", 1)[1]
            .split("(:action", 1)[0]
            .split(":effect", 1)[1]
        )
        assert "(not (inreceptacle ?o ?r))" in pickup and "(isclean ?o)" in clean
        specific = dict(
            run=run,
            goal_requires_clean_and_membership_of_same_object=True,
            target_instances=1,
            initial_parents_of_target=2,
            one_parent_is_requested_destination=True,
            pickup_decision=take["decision"],
            picked_from_the_other_recorded_parent=True,
            pickup_effect_removes_only_named_object_parent_pair=True,
            initial_clean_facts=0,
            explicit_place_commands=places,
            clean_decision=final["decision"],
            clean_effect_adds_isClean=True,
            official_won=True,
            official_done=True,
            official_score=1,
            embedded_domain_sha256=sha(game["pddl_domain"].encode()),
            official_result_retained=True,
        )
    save(
        R / "goal_audit.json",
        dict(
            scope="All 30 already-sealed train games; only initial PDDL membership, embedded rule definitions and archived natural responses. No new arm, trajectory or model call.",
            per_case=per_case,
            target_with_destination_and_other_parent=flagged,
            observed_clean_only_win=specific,
            count_games=len(per_case),
            model_calls=0,
            env_steps=0,
        ),
    )
    print(
        "post-seal initial-state audit",
        flagged,
        "observed clean-only win",
        specific["run"],
    )


if __name__ == "__main__":
    audit()
