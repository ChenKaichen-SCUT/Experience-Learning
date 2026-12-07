"""Paired incidence of grounded behavior and the unchanged ALF2-R ordinary recovery sequence."""

from collections import defaultdict
from alf3_common import ARMS, CASES, P, R, lines, read, save
from alf3_stats import PAIRS


def analyze():
    assert (P / "main_seal.json").exists()
    raw = defaultdict(list)
    obj = defaultdict(list)
    result = {}
    for e in lines(R / "behavior_events.redacted.jsonl"):
        raw[e["run"]].append(e)
    for e in lines(R / "object_events.redacted.jsonl"):
        obj[e["run"]].append(e)
    counts = defaultdict(dict)
    for run, es in raw.items():
        os = obj[run]
        assert len(os) == len(es)
        motif = []
        for i, x in enumerate(es[1:], 1):
            if (
                es[i - 1]["nothing"]
                and x["new_arrival"]
                and x["verb"] == "go"
                and x["feedback"] == "arrive"
            ):
                pickups = [
                    o["d"] for o in os[i : i + 5] if "target_pickup" in o["events"]
                ]
                motif.append(
                    dict(
                        refusal=es[i - 1]["d"],
                        new_travel=x["d"],
                        following_target_pickups=pickups,
                        future_available=len(es[i : i + 5]),
                        receipt=x["event_file_sha256"],
                    )
                )
        result[run] = motif
        for tag in (
            "wrong_pickup",
            "wrong_treatment",
            "wrong_delivery",
            "same_instance_redelivery",
            "pickup_after_delivery",
            "target_pickup",
            "target_treatment",
            "treated_instance_delivery",
        ):
            counts[tag][run] = sum(tag in o["events"] for o in os)
        counts["old_unseen_rejected"][run] = sum(o["old_unseen_rejected"] for o in os)
        counts["refusal_then_new_travel_then_pickup"][run] = sum(
            bool(r["following_target_pickups"]) for r in motif
        )
    pairs = {}
    for tag, v in counts.items():
        pairs[tag] = {}
        for key, (a, b) in PAIRS.items():
            pairs[tag][key] = dict(
                stopped_appearing=[
                    c for c in CASES if v[c + "-" + a] > 0 and v[c + "-" + b] == 0
                ],
                began_appearing=[
                    c for c in CASES if v[c + "-" + a] == 0 and v[c + "-" + b] > 0
                ],
                both_present=[
                    c for c in CASES if v[c + "-" + a] > 0 and v[c + "-" + b] > 0
                ],
            )
    save(
        R / "transfer_behavior.json",
        dict(
            scope="exploratory post-seal paired presence/absence, not an independently randomized event; historical sequence definition unchanged from ALF2-R",
            motif_by_arm={
                a: dict(
                    travel_events=sum(
                        len(v) for k, v in result.items() if k.endswith("-" + a)
                    ),
                    games_with_completed_sequence=sum(
                        bool(n)
                        for k, n in counts[
                            "refusal_then_new_travel_then_pickup"
                        ].items()
                        if k.endswith("-" + a)
                    ),
                )
                for a in ARMS
            },
            per_run_motif=result,
            paired_incidence=pairs,
        ),
    )


if __name__ == "__main__":
    analyze()
