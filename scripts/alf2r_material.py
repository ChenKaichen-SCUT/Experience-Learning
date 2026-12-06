"""Bind each immutable ordinary event to its source. No menus, hidden facts or answers in rendered records."""

import itertools
from collections import defaultdict
from alf2_prepare import ordinary
from alf2_recovery import checkpoints
from alf2r_common import (
    MIX,
    GUARDS,
    ROOT,
    W,
    W1,
    W2,
    digest,
    events,
    filehash,
    lines,
    read,
    save,
    sha,
)

HIST = ("B03", "B22", "B08", "B05", "B27", None)
DIAG_WINDOWS = [
    {3: [(9, 14), (12, 14)], 1: [(15, 19)]},
    {1: [(24, 30)], 2: [(33, 34)], 3: [(39, 50)]},
    {1: [(6, 10)], 2: [(6, 11)], 3: [(6, 11)]},
    {2: [(17, 22)], 1: [(23, 25)]},
    {1: [(1, 4), (48, 50)], 2: [(3, 10)], 3: [(3, 10)]},
    {},
]
T_WINDOWS = [
    ("B08", [(1, 6, 10), (3, 6, 8)]),
    ("B27", [(2, 6, 10), (1, 1, 4)]),
    ("B22", [(1, 25, 30), (3, 42, 45)]),
]


def load_pack(c):
    return read(W / "materials" / (c + ".json"))


def all_events(pack):
    return {e["id"]: e for run in pack for e in run["events"]}


def bind(c):
    p = W2 / "imports" / (c + ".json")
    assert (
        filehash(p) == read(ROOT / "protocol/alf2/source_selection.json")["packets"][c]
    )
    out = []
    n = 0
    for h in read(p):
        run = h["run"]
        timeline = ordinary(run)
        assert timeline == h["timeline"]
        hist = events(W1 / "episodes" / run)
        records = []
        before = timeline[0]["observation"]
        for local, event in zip(timeline[1:], hist, strict=True):
            n += 1
            eid = f"E{n:03}"
            d = event["decision"]
            req = read(W1 / "episodes" / run / "http" / (event["id"] + ".request.json"))
            assert (
                before == req["messages"][-1]["content"]
                and digest(req["messages"]) == event["prefix_sha256"]
            )
            records.append(
                dict(
                    id=eid,
                    run=run,
                    decision=d,
                    step=event["steps"],
                    outcome=h["status"],
                    before=before,
                    action=local["actor"],
                    after=local["feedback"],
                    header=h["status"],
                    prefix_sha256=event["prefix_sha256"],
                    event_file_sha256=filehash(
                        W1 / "episodes" / run / (event["id"] + ".event.json")
                    ),
                )
            )
            before = local["feedback"]
        out.append(
            dict(
                run=run,
                outcome=h["status"],
                reset=timeline[0]["observation"],
                events=records,
            )
        )
    save(W / "materials" / (c + ".json"), out)


def make_set(pack, windows):
    return {
        e["id"]
        for p in pack
        for e in p["events"]
        if any(
            lo <= e["decision"] <= hi for lo, hi in windows.get(int(p["run"][-1]), [])
        )
    }


def render(pack, selected=None, compact=False):
    if not pack:
        return "No historical attempts, actions, observations or outcomes are supplied."
    out = []
    for p in pack:
        out.append(
            f"RUN {p['run']} | official outcome: {p['outcome']}\nRESET: " + p["reset"]
        )
        keep = [e for e in p["events"] if selected is None or e["id"] in selected]
        d = 0
        prior = None
        for e in keep:
            if d + 1 < e["decision"]:
                out.append(f"[steps {d + 1}–{e['decision'] - 1} omitted; not evidence]")
            before = e["before"]
            if compact and prior and d + 1 == e["decision"]:
                before = "(previous AFTER, " + prior + ")"
            out.append(
                f"[{e['id']}] decision {e['decision']}\nBEFORE: {before}\nACTION: {e['action']}\nAFTER: {e['after']}"
            )
            d = e["decision"]
            prior = e["id"]
        if d < len(p["events"]):
            out.append(f"[steps {d + 1}–{len(p['events'])} omitted; not evidence]")
    return "\n".join(out)


def learn_windows():
    metrics = defaultdict(list)
    for e in lines(ROOT / "reports/alf1/behavior_events.redacted.jsonl"):
        if e["phase"] == "core":
            metrics[e["run"]].append(e)
    packs = {p["case"]: p for p in lines(ROOT / "reports/alf1/case_packets.jsonl")}
    out = {}
    for c in MIX:
        p = load_pack(c)
        ranges = defaultdict(list)

        def around(run, d, r):
            if d:
                ranges[int(run[-1])].append((d - r, d + r))

        for pair in sorted(
            packs[c]["comparisons"], key=lambda x: (x["shortest_win"], x["failure"])
        ):
            for run in (pair["shortest_win"], pair["failure"]):
                around(run, pair["pair"]["first_command_difference"], 2)
            for k, run in (
                ("success", pair["shortest_win"]),
                ("failure", pair["failure"]),
            ):
                if pair.get("opportunities"):
                    around(run, pair["opportunities"][0][k]["d"], 2)
        for h in p:
            run = h["run"]
            es = metrics[run]
            triggers = [v for v in checkpoints(es) if v["type"] in ("R3", "S3")]
            if triggers:
                first = min(triggers, key=lambda r: r["at"])
                for k in ("start", "at"):
                    around(run, first[k], 2)
            for tag in (
                "target_pickup",
                "required_processing",
                "target_placed_in_requested_destination",
                "lamp_used_while_holding_target",
            ):
                around(
                    run, next((e["d"] for e in es if tag in e["goal_events"]), None), 1
                )
            ds = [e["d"] for e in es if e["distinct_target_delivered"]]
            if len(ds) > 1:
                around(run, ds[1], 1)
            first = next((e["d"] for e in es if e["nothing"]), None)
            if first:
                ranges[int(run[-1])].append((first, first + 1))
            ranges[int(run[-1])].append((len(es) - 1, len(es)))
        out[c] = sorted(make_set(p, ranges))
    return out


def t_pair(c, ranges):
    p = load_pack(c)
    parts = []
    refs = []
    for rn, lo, hi in ranges:
        h = next(x for x in p if int(x["run"][-1]) == rn)
        es = h["events"][lo - 1 : hi]
        assert len(es) == hi - lo + 1
        parts.append(
            f"Past attempt {h['run']}, eventual outcome {h['outcome']}. Excerpt steps {lo}-{hi} of {len(h['events'])}."
        )
        for i, e in enumerate(es):
            if not i:
                parts.append("Before: " + e["before"])
            parts.extend([f"{e['decision']} {e['action']}", e["after"]])
            refs.append(
                dict(
                    run=h["run"],
                    d=e["decision"],
                    file=e["event_file_sha256"],
                    before=sha(e["before"].encode()),
                    action=sha(e["action"].encode()),
                    after=sha(e["after"].encode()),
                )
            )
    return "\n".join(parts), refs
