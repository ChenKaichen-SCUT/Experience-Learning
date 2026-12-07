"""Post-experiment replay of the historical cleaning example in its own training game."""

import re

from expel_paths import DATA, OUT, filehash, lines, packed, read, save, sha
from alf1_common import Worker


def review():
    assert read(OUT / "metrics_summary.json")["complete"]
    historical = next(
        r
        for r in lines(OUT / "experience_pool.jsonl")
        if r["trajectory_id"] == "B13-r1"
    )
    source = DATA / "train" / historical["game_path"]
    assert filehash(source) == historical["game_sha256"]
    game = read(source)
    setup, goal = game["pddl_problem"].split("(:goal", 1)
    (mug,) = re.findall(r"\(objectType (\S+) MugType\)", setup)
    memberships = [
        line.strip() for line in setup.splitlines() if f"(inReceptacle {mug} " in line
    ]

    def domain_line(action, effect):
        block = (
            game["pddl_domain"]
            .split("(:action " + action + "\n", 1)[1]
            .split("(:action", 1)[0]
        )
        return next(
            line.strip() for line in block.splitlines() if line.strip() == effect
        )

    commands = game["walkthrough"]
    steps = []
    with Worker("expel0-source-clean") as worker:
        initial = worker.call("reset", case=historical["game_alias"])
        assert sha(packed(initial)) == historical["reset_sha256"]
        for command in commands:
            steps.append(
                dict(command=command, environment=worker.call("step", command=command))
            )
    assert (
        not any(s["environment"]["won"] for s in steps[:-1])
        and steps[-1]["environment"]["won"]
    )
    actors = [row["action"] for row in historical["trajectory"] if row["action"]]
    save(
        OUT / "diagnostics/historical_clean_replay.json",
        dict(
            source_trajectory=historical["trajectory_id"],
            split="train",
            game_path=historical["game_path"],
            game_sha256=historical["game_sha256"],
            source_receipt_sha256=historical["source_sha256"],
            task=historical["task_description"],
            original_actions=actors,
            initial_mug_memberships=memberships,
            goal_pddl=("(:goal" + goal).strip(),
            pickup_removal=domain_line("PickupObject", "(not (inReceptacle ?o ?r))"),
            cleaning_effect=domain_line("CleanObject", "(isClean ?o)"),
            walkthrough=commands,
            reset=initial,
            replay=steps,
            model_calls=0,
        ),
    )


if __name__ == "__main__":
    review()
