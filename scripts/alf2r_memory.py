"""Exploratory, post-seal checks on direct example use. Measures resemblance, never attribution."""

from collections import defaultdict
from alf1_metrics import command_objects
from alf2r_common import P, R, W, W1, events, filehash, jsonl, lines, read, save


def analyze():
    assert (P / "main_seal.json").is_file()
    assets = read(P / "asset_freeze.json")
    if assets["route"] != "T":
        return
    ref = assets["assets"]["T"]["refs"]
    old = {}
    for r in ref:
        d = r["d"]
        path = W1 / "episodes" / r["run"] / (f"d{d:03}.event.json")
        assert filehash(path) == r["file"]
        cmd = read(path)["command"]
        if cmd and command_objects(cmd):
            old.setdefault(cmd, []).append([r["run"], d])
    metrics = defaultdict(list)
    tables = []
    for e in lines(R / "behavior_events.redacted.jsonl"):
        metrics[e["run"]].append(e)
    for row in lines(R / "task_results.jsonl"):
        run = row["run"]
        path = W / "episodes" / run
        raw = events(path)
        es = metrics[run]
        visible = set(
            x.lower() for x in command_objects(read(path / "reset.json")["observation"])
        )
        exact = []
        outside = []
        patterns = []
        for i, (step, e) in enumerate(zip(raw, es, strict=True)):
            cmd = step["command"]
            if cmd in old:
                missing = set(command_objects(cmd)) - visible
                rec = dict(
                    d=e["d"],
                    action=e["action"],
                    receipt=e["event_file_sha256"],
                    matched_windows=old[cmd],
                    numbered_operands_previously_unseen=len(missing),
                    listed=e["listed"],
                    rejected=e["nothing"],
                    goal=e["goal_events"],
                )
                exact.append(rec)
                if missing:
                    outside.append(rec)
            if (
                i
                and es[i - 1]["nothing"]
                and e["verb"] == "go"
                and e["feedback"] == "arrive"
                and e["new_arrival"]
            ):
                following = es[i : i + 5]
                patterns.append(
                    dict(
                        d=e["d"],
                        receipt=e["event_file_sha256"],
                        new_entities=e["newly_named_entities"],
                        goal_within_five=[
                            dict(
                                d=x["d"],
                                goals=x["goal_events"],
                                receipt=x["event_file_sha256"],
                            )
                            for x in following
                            if x["goal_events"]
                        ],
                        target_taken_within_five=any(
                            "target_pickup" in x["goal_events"] for x in following
                        ),
                        available_decisions=len(following),
                    )
                )
            if e["dispatched"]:
                visible.update(command_objects(step["after"]["observation"]))
        tables.append(
            dict(
                run=run,
                arm=row["arm"],
                case=row["case"],
                won=row["won"],
                exact_numbered=exact,
                exact_with_unseen_operand=outside,
                recovery_motif=patterns,
                look_count=sum(e["action"] == "look" for e in es),
                inventory_count=sum(e["action"] == "inventory" for e in es),
                distinct_new_arrivals=sum(e["new_arrival"] for e in es),
                all_refusals=sum(e["nothing"] for e in es),
            )
        )
    jsonl(R / "direct_memory_checks.jsonl", tables)
    summary = {}
    for a in assets["arms"]:
        rs = [r for r in tables if r["arm"] == a]
        maps = {}
        for k in ("exact_numbered", "exact_with_unseen_operand", "recovery_motif"):
            maps[k] = dict(
                events=sum(len(r[k]) for r in rs), games=sum(bool(r[k]) for r in rs)
            )
        maps.update(
            unseen_rejected=sum(
                x["rejected"] for r in rs for x in r["exact_with_unseen_operand"]
            ),
            games_with_refusal_then_travel_then_pickup=sum(
                any(x["target_taken_within_five"] for x in r["recovery_motif"])
                for r in rs
            ),
            looks=sum(r["look_count"] for r in rs),
            inventory=sum(r["inventory_count"] for r in rs),
            new_arrivals=sum(r["distinct_new_arrivals"] for r in rs),
        )
        summary[a] = maps
    save(
        R / "direct_memory_summary.json",
        dict(
            arms=summary,
            scope="Exploratory post-seal; exact old numbered commands and actors' ordinary observation history only. Common household actions can match by coincidence.",
            motif="Immediately after real refusal: accepted travel to first-visited location, followed within the next five decisions including travel by a target pickup. Reported separately from preregistered R1/R3/S3.",
        ),
    )


if __name__ == "__main__":
    analyze()
