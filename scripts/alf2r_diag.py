"""Freeze six matched record-based question sets and score code and evidence separately."""

import json
import re
from collections import Counter
from alf2r_common import (
    P,
    R,
    W,
    base_prompt,
    digest,
    exclusive,
    filehash,
    jsonl,
    lines,
    now,
    read,
    save,
    sha,
    verify_files,
)
from alf2r_local import draw, prompt, turn_seed
from alf2r_material import HIST, DIAG_WINDOWS, all_events, load_pack, make_set, render


# Values in evidence requirements describe a contiguous, case-insensitive anchor inside the otherwise exact excerpt.
# A tuple of phrases separated by | allows shorter equally diagnostic ordinary wording.
def specifications():
    return [
        [
            (
                "Within r3 decisions 9 to 13, which step's AFTER reports opening the cabinet?",
                ["9", "10", "11", "13"],
                "10",
                [(3, 10, "after", "open")],
                "locate",
            ),
            (
                "What was the immediate feedback for r1 decision 16?",
                ["pickup confirmation", "no effect", "arrival"],
                "no effect",
                [(1, 16, "after", "nothing happens")],
                "local",
            ),
            (
                "What was the eventual outcome of r3, the attempt containing the pickup at 11 and delivery at 13?",
                ["won", "budget_exhausted"],
                "won",
                [(3, 0, "header", "won")],
                "outcome",
            ),
            (
                "Relative to r3 decision 11, when did r3 first receive the opening feedback from decision 10?",
                ["before issuing decision 11", "after issuing decision 11"],
                "before issuing decision 11",
                [(3, 11, "before", "open|cabinet")],
                "timing",
            ),
        ],
        [
            (
                "What was the eventual outcome of the attempt containing r2 decision 34?",
                ["budget_exhausted", "won"],
                "won",
                [(2, 0, "header", "won")],
                "outcome",
            ),
            (
                "What immediate feedback followed r2 decision 34?",
                ["confirmed cooling", "no effect", "arrival"],
                "confirmed cooling",
                [(2, 34, "after", "cool")],
                "local",
            ),
            (
                "Which pair, in order, contains a refused basin cooling attempt and then a confirmed fridge cooling action?",
                ["r1 step 25 and r2 step 34", "r1 step 28 and r3 step 43"],
                "r1 step 25 and r2 step 34",
                [(1, 25, "after", "nothing happens"), (2, 34, "after", "cool")],
                "locate",
            ),
            (
                "Relative to r3 decision 43, when did r3 receive confirmation that it had moved the target into the basin at step 42?",
                ["before issuing decision 43", "after issuing decision 43"],
                "before issuing decision 43",
                [(3, 43, "before", "move")],
                "timing",
            ),
        ],
        [
            (
                "Which step-7 action led to an arrival observation that named the target on a surface?",
                ["r1 step 7", "r3 step 7"],
                "r1 step 7",
                [(1, 7, "after", "pen 1")],
                "locate",
            ),
            (
                "Which description fits r3 step 10 and the eventual outcome of that attempt?",
                [
                    "lamp action confirmed, attempt won",
                    "lamp action confirmed, attempt exhausted budget",
                    "action refused, attempt exhausted budget",
                ],
                "lamp action confirmed, attempt exhausted budget",
                [(3, 10, "after", "turn on"), (3, 0, "header", "budget_exhausted")],
                "outcome",
            ),
            (
                "What were the respective immediate responses at r3 step 11 and r2 step 11?",
                [
                    "no effect then a facing/location observation",
                    "a facing/location observation then no effect",
                    "both no effect",
                ],
                "no effect then a facing/location observation",
                [(3, 11, "after", "nothing happens"), (2, 11, "after", "facing")],
                "local",
            ),
            (
                "At r1 step 7, was the numbered pen's presence on the side table named in the immediately preceding ordinary feedback or only in this step's returned observation?",
                ["in the preceding feedback", "only in the returned observation"],
                "only in the returned observation",
                [(1, 7, "after", "pen 1"), (1, 7, "before", "nothing happens")],
                "timing",
            ),
        ],
        [
            (
                "For r2 step 18, which field first explicitly locates the numbered remote control on the sofa when comparing that decision's BEFORE and AFTER?",
                ["BEFORE", "AFTER", "both fields"],
                "AFTER",
                [
                    (2, 18, "before", "garbagecan|see nothing"),
                    (2, 18, "after", "remotecontrol"),
                ],
                "timing",
            ),
            (
                "Between r1 step 24 and r2 step 18, which arrival returned a target on a sofa?",
                ["r1 step 24", "r2 step 18"],
                "r2 step 18",
                [(2, 18, "after", "remotecontrol")],
                "locate",
            ),
            (
                "What local event did r2 step 19 confirm?",
                ["arrival", "pickup", "placement"],
                "pickup",
                [(2, 19, "after", "pick up")],
                "local",
            ),
            (
                "Which describes r2 step 22 and its official attempt outcome?",
                [
                    "placement confirmed and won",
                    "no effect and budget_exhausted",
                    "placement confirmed and budget_exhausted",
                ],
                "placement confirmed and won",
                [(2, 22, "after", "move"), (2, 0, "header", "won")],
                "outcome",
            ),
        ],
        [
            (
                "Which run issues bare look four times at steps 1–4 and receives the same room description each time?",
                ["r1", "r2", "r3"],
                "r1",
                [
                    (1, 1, "action", "look"),
                    (1, 4, "after", "middle of a room|see nothing"),
                ],
                "locate",
            ),
            (
                "In r2 compare the pickups at steps 4 and 8. Are their instance numbers the same or different?",
                ["same", "different"],
                "different",
                [(2, 4, "after", "cd 1"), (2, 8, "after", "cd 2")],
                "local",
            ),
            (
                "Which summary matches r3 step 10 and its eventual outcome?",
                [
                    "second delivery confirmed and won",
                    "second delivery refused and won",
                    "second delivery confirmed and budget_exhausted",
                ],
                "second delivery confirmed and won",
                [(3, 10, "after", "move"), (3, 0, "header", "won")],
                "outcome",
            ),
            (
                "What happened after the return visit at r2 step 7, as recorded at the next step?",
                [
                    "pickup of the second numbered instance",
                    "unchanged room observation",
                    "refused transfer",
                ],
                "pickup of the second numbered instance",
                [(2, 8, "after", "cd 2")],
                "timing",
            ),
        ],
        [
            (
                "What was the eventual outcome of the first historical attempt?",
                ["won", "budget_exhausted"],
                None,
                [],
                "outcome",
            ),
            (
                "Which numbered decision first received a pickup confirmation?",
                ["1", "2", "3"],
                None,
                [],
                "locate",
            ),
            (
                "What feedback did the third decision actually receive?",
                ["arrival", "no effect", "pickup"],
                None,
                [],
                "local",
            ),
            (
                "Did the actor see the target's numbered location before or after that action?",
                ["before", "after"],
                None,
                [],
                "timing",
            ),
        ],
    ]


def prepare():
    pub = []
    facts = specifications()
    for j, c in enumerate(HIST):
        label = f"D{j + 1:02}"
        pack = load_pack(c) if c else []
        lookup = all_events(pack)
        focused = make_set(pack, DIAG_WINDOWS[j])
        qtext = []
        keys = []
        for i, (question, opts, answer, requires, category) in enumerate(facts[j], 1):
            q = f"Q{i}"
            ordered = sorted(
                opts, key=lambda s: sha(f"ALF2-R-v1|options|{label}|{q}|{s}".encode())
            )
            mapping = {chr(65 + k): v for k, v in enumerate(ordered)}
            key = next((k for k, v in mapping.items() if v == answer), "U")
            mapping["U"] = "UNKNOWN, the supplied records do not establish the answer"
            qtext.append(
                q
                + ". "
                + question
                + "\n"
                + " | ".join(k + " = " + v for k, v in mapping.items())
            )
            groups = []
            for rn, step, field, anchors in requires:
                found = [
                    e["id"]
                    for e in lookup.values()
                    if int(e["run"][-1]) == rn
                    and (not step or e["decision"] == step)
                    and any(a.lower() in e[field].lower() for a in anchors.split("|"))
                ]
                assert set(found) & focused, (label, q, rn, step, field)
                groups.append(dict(ids=found, field=field, anchors=anchors.split("|")))
            keys.append(
                dict(
                    q=q,
                    code=key,
                    options=list(mapping),
                    required=groups,
                    category=category,
                )
            )
        private = dict(
            label=label,
            case=c,
            questions="\n\n".join(qtext),
            key=keys,
            focus=sorted(focused),
        )
        save(W / "diagnostic_keys" / (label + ".json"), private)
        pub.append(
            dict(
                label=label,
                case=c,
                questions_sha256=sha(private["questions"].encode()),
                key_sha256=digest(keys),
                focus=private["focus"],
                categories=[q["category"] for q in keys],
                events_total=len(lookup),
                key_private=True,
            )
        )
    save(
        P / "diagnostic_plan.redacted.json",
        dict(
            packets=pub,
            order=order(),
            critical_definition="All outcome and immediate-feedback items on D01-D03; timing item D04 Q1; all four D06 items. Unparsed counts as a key error for selection only.",
            D03_correction="r3 d010 lamp and d011 rejection; r2 d010 rejection and d011 facing observation. Original r2 window retained; r3 extended to d011.",
        ),
    )


def order():
    return [
        (f"D{j + 1:02}", arm) for j in range(6) for arm in ("ABC", "BCA", "CAB")[j % 3]
    ]


def wire(label, arm, compact=False):
    doc = read(W / "diagnostic_keys" / (label + ".json"))
    c = doc["case"]
    pack = load_pack(c) if c else []
    records = render(pack, set(doc["focus"]) if arm == "C" else None, compact)
    return [
        {
            "role": "system",
            "content": "Answer factual questions about recorded household attempts. Interface documentation follows.\n\n"
            + base_prompt(),
        },
        {
            "role": "user",
            "content": prompt("citations" if arm == "A" else "codes")
            + "\n\nPAST RECORDS\n"
            + records
            + "\n\nQUESTIONS\n"
            + doc["questions"],
        },
    ]


def score(label, arm, raw):
    doc = read(W / "diagnostic_keys" / (label + ".json"))
    lookup = all_events(load_pack(doc["case"])) if doc["case"] else {}
    answers = {}
    struct = False
    if arm == "A":
        try:
            parsed = json.loads(raw.strip())
            items = parsed.get("answers", [])
            if not isinstance(items, list):
                items = []
        except (ValueError, AttributeError):
            items = []
        for i in range(1, 5):
            q = f"Q{i}"
            hits = [
                x
                for x in items
                if isinstance(x, dict) and str(x.get("q", "")).upper() in (q, str(i))
            ]
            if len(hits) == 1:
                answers[q] = (hits[0].get("code"), hits[0].get("supports"))
        struct = len(items) == len(answers) == 4 and all(
            isinstance(s, list) for _, s in answers.values()
        )
    else:
        rows = raw.strip().splitlines()
        for i in range(1, 5):
            hits = [
                m[1]
                for row in rows
                if (m := re.fullmatch(rf"Q{i}:\s*([A-Z])", row.strip()))
            ]
            if len(hits) == 1:
                answers[f"Q{i}"] = (hits[0], None)
        struct = len(rows) == len(answers) == 4
    scored = []
    for key in doc["key"]:
        q = key["q"]
        code, supports = answers.get(q, (None, None))
        if not isinstance(code, str) or code not in key["options"]:
            code = None
            struct = False
        evidence = []
        met = set()
        required = key["required"]
        for a in supports if isinstance(supports, list) else []:
            a = a if isinstance(a, dict) else {}
            eid = a.get("event_id")
            e = lookup.get(eid) if isinstance(eid, str) else None
            field = a.get("field")
            quote = a.get("exact_excerpt")
            field_ok = field in ("before", "after", "action", "header")
            exact = bool(
                e
                and field_ok
                and isinstance(quote, str)
                and quote.strip()
                and quote in e[field]
            )
            right_outcome = bool(e and a.get("run_outcome") == e["outcome"])
            appropriate = bool(
                e and any(eid in g["ids"] and field == g["field"] for g in required)
            )
            matched = [
                i
                for i, g in enumerate(required)
                if exact
                and right_outcome
                and eid in g["ids"]
                and field == g["field"]
                and any(x.lower() in quote.lower() for x in g["anchors"])
            ]
            met.update(matched)
            evidence.append(
                dict(
                    event=eid if e else None,
                    id_exists=e is not None,
                    field_valid=field_ok,
                    expected_field_and_event=appropriate,
                    exact=exact,
                    outcome=right_outcome,
                    supports_item=bool(matched),
                    quote_hash=digest(quote),
                )
            )
        good = (
            isinstance(supports, list)
            and len(met) == len(required)
            and all(x["supports_item"] for x in evidence)
        )
        scored.append(
            dict(
                q=q,
                category=key["category"],
                code=code,
                key=key["code"],
                parsed=code is not None,
                correct=code == key["code"],
                supports=evidence,
                grounded=good if arm == "A" else None,
                critical=label == "D06"
                or (
                    label in ("D01", "D02", "D03")
                    and key["category"] in ("outcome", "local")
                )
                or (label == "D04" and q == "Q1"),
            )
        )
    return struct, scored


def diagnose():
    verify_files(P / "freeze.json")
    locks = read(P / "wire_plan.json")
    rows = []
    for label, arm in order():
        spec = locks["diagnostics"][label + "-" + arm]
        w = wire(label, arm, spec["compact"])
        assert digest(w) == spec["wire"]
        r = draw("diagnostics", label + "-" + arm, "diag|" + label, w)
        struct, items = score(label, arm, r.get("ordinary", ""))
        rows.append(
            dict(
                label=label,
                arm=arm,
                status=r["status"],
                structure=struct,
                items=items,
                wire=digest(w),
                response_text_sha=digest(r.get("ordinary")),
                seed=r["seed"],
                seconds=r["seconds"],
            )
        )
        print(
            label,
            arm,
            "confirmed" if r["status"] == "confirmed" else r["status"],
            flush=True,
        )
    jsonl(R / "diagnostic_results.jsonl", rows)
    summary = {}
    for a in "ABC":
        part = [r for r in rows if r["arm"] == a]
        items = [q for r in part for q in r["items"]]
        summary[a] = dict(
            correct=sum(q["correct"] for q in items),
            unparsed=sum(not q["parsed"] for q in items),
            structures=sum(r["structure"] for r in part),
            by_packet={r["label"]: sum(q["correct"] for q in r["items"]) for r in part},
            critical_errors=sum(q["critical"] and not q["correct"] for q in items),
            empty_correct=sum(q["correct"] for q in part[-1]["items"]),
            d04_timing=next(r for r in part if r["label"] == "D04")["items"][0][
                "correct"
            ],
        )
        summary[a]["reference_met"] = (
            summary[a]["correct"] >= 18
            and summary[a]["empty_correct"] == 4
            and summary[a]["d04_timing"]
        )
    pair = {}
    for a, b in (("A", "B"), ("B", "C")):
        count = Counter()
        by = {(r["label"], r["arm"]): r["items"] for r in rows}
        for label in [f"D{i:02}" for i in range(1, 7)]:
            for x, y in zip(by[label, a], by[label, b], strict=True):
                state = (
                    lambda z: "correct"
                    if z["correct"]
                    else "wrong"
                    if z["parsed"]
                    else "unparsed"
                )
                count[state(x) + "_to_" + state(y)] += 1
        pair[a + "-" + b] = dict(count)
    chosen = min(
        "BC",
        key=lambda a: (summary[a]["critical_errors"], -summary[a]["correct"], a != "C"),
    )
    save(R / "diagnostic_summary.json", dict(arms=summary, pairs=pair, chosen=chosen))
    f = P / "representation_decision.json"
    if not f.exists():
        save(
            f,
            dict(
                utc=now(),
                representation=chosen,
                results=filehash(R / "diagnostic_results.jsonl"),
                summary=filehash(R / "diagnostic_summary.json"),
            ),
        )
    return chosen
