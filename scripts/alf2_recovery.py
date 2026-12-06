"""Prospective checkpoints. Uses feedback from all runs, including successful ones."""

import itertools


def next_properties(e):
    if e is None:
        return None
    return dict(
        d=e["d"],
        format_valid=e["kind"] in ("action", "stop"),
        command_form=e["kind"] == "action",
        listed=e["listed"],
        accepted=e["dispatched"] and not e["nothing"],
        new_place=e["new_arrival"],
        new_entities=e["newly_named_entities"],
        target_mentioned=e["target_mentioned"],
        new_target_option=e["target_pickup_newly_listed"],
        target_taken="target_pickup" in e["goal_events"],
        goal_events=e["goal_events"],
        action=e["action"],
        receipt=e["event_file_sha256"],
    )


def checkpoints(es):
    if not es:
        return []
    found = []

    def mark(tag, start, at, end, strong=None):
        e = es[at]
        future = es[at + 1 : at + 6]
        nxt = future[0] if future else None
        fs = next_properties(nxt)
        if fs is not None:
            fs["different_command"] = (
                nxt["dispatched"] and nxt["command_sha256"] != e["command_sha256"]
            )
        found.append(
            dict(
                run=e["run"],
                case=e["case"],
                type=tag,
                start=es[start]["d"],
                at=e["d"],
                end=es[end]["d"],
                length=end - start + 1,
                strong=strong,
                threshold_receipt=e["event_file_sha256"],
                at_observation_sha256=e["response_observation_sha256"],
                censored=nxt is None,
                next=fs,
                horizon=len(future),
                horizon_censored=len(future) < 5 and not any(x["won"] for x in future),
                new_place_5=any(x["new_arrival"] for x in future),
                new_entity_5=any(x["newly_named_entities"] for x in future),
                new_target_option_5=any(
                    x["target_pickup_newly_listed"] for x in future
                ),
                target_substep_5=any(
                    any(s != "official_win" for s in x["goal_events"]) for x in future
                ),
                won_5=any(x["won"] for x in future),
            )
        )

    for i, e in enumerate(es):
        if e["nothing"] and e["dispatched"]:
            mark("R1", i, i, i)
    for tag in ("R3", "S3"):

        def key(pair):
            _, e = pair
            if tag == "R3":
                return e["command_sha256"] if e["dispatched"] and e["nothing"] else None
            return (
                e["response_observation_sha256"]
                if e["action"] == "look" and e["listed"] and not e["nothing"]
                else None
            )

        for value, items in itertools.groupby(enumerate(es), key):
            section = list(items)
            if value is None or len(section) < 3:
                continue
            i = section[0][0]
            if tag == "S3":
                assert not any(e["newly_named_entities"] for _, e in section[1:])
            strong = (
                all(
                    e["observable_same"] and e["legal_travel_options"] > 0
                    for _, e in section[:3]
                )
                if tag == "S3"
                else None
            )
            mark(tag, i, i + 2, section[-1][0], strong)
    return sorted(found, key=lambda x: (x["at"], x["type"]))


def probe_choices(rows, checkpoints_by_run, floors):
    by = {r["run"]: r for r in rows}
    winners = []
    used = set()
    for good in (True, False):
        for case in sorted(floors):
            o, l = (by[case + "-" + a] for a in ("O", "L"))
            if "technical_unknown" in (o["status"], l["status"]):
                continue
            if (l["status"] == "won") != good or (o["status"] == "won") == good:
                continue
            if good and not any(
                any(s != "official_win" for s in tags) for d, tags in l["goal_progress"]
            ):
                continue
            if floors[case] in used:
                continue
            source = o if good else l
            relevant = [
                v
                for v in checkpoints_by_run.get(source["run"], [])
                if v["type"] in ("R3", "S3") and not v["censored"]
            ]
            if relevant:
                v = min(relevant, key=lambda x: (x["at"], x["type"]))
                winners.append(
                    dict(
                        case=case,
                        source=source["run"],
                        prefix_decisions=v["at"],
                        type=v["type"],
                        floor=floors[case],
                        orientation="rescue" if good else "regression",
                    )
                )
                used.add(floors[case])
                break
    return winners
