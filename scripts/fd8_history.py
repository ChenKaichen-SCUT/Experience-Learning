"""Pass A uses actual tool batches and question-side clues. No gold, source bodies or new tool outputs."""

from collections import Counter, defaultdict

from common import table
from fd5_retrieve import visible_docs
from fd6_cases import ledger
from fd7_cases import ledger6
from fd8_common import (
    FD,
    LOCAL,
    ROOT,
    P,
    R,
    array,
    digest,
    filehash,
    init,
    lock,
    read,
    sha,
)

ANCHORS = ("T07", "F03", "N01", "T02", "F02", "F06", "T03", "N03")


def windows(base):
    return [
        (str(d["docid"]), d["snippet"], i, j)
        for i, m in enumerate(base["wire"])
        if m["role"] == "tool"
        for j, d in enumerate(visible_docs(m["content"]), 1)
    ]


def historical_budgets(states):
    result = {}
    for c, v in states.items():
        st = v["stage"]
        original = read(ROOT / "protocol" / st / "plan.json")
        if st in ("fd2", "fd3"):
            ops, decisions = original["search_per_arm"], original["decisions_per_arm"]
        elif st == "fd5":
            trajectory = read(
                LOCAL / st / "runs" / (c + "-" + v["arm"] + ".trajectory.json")
            )
            ops, decisions = trajectory["tool_limit"], trajectory["decision_limit"]
        else:
            ops, decisions = (
                original["max_operations"],
                original["max_regular_decisions"],
            )
        result[c] = {
            "stage": st,
            "original_operation_cap": ops,
            "original_decision_cap": decisions,
            "original_remaining_operations": ops - v["prior_operations"],
            "original_remaining_decisions": decisions - v["prior_decisions"],
        }
    return lock(
        P / "historical_budget_audit.json",
        {
            "original": result,
            "legacy_label": "remaining_operations and remaining_decisions in the sealed FD8 history.lock use the FD8 50-operation reference. For the three offline-only FD2 rows use these original stage limits. No FD2 row entered the paid local queue.",
        },
    )


def collect():
    init()
    clue_file = FD / "blind/curator.json"
    hints = read(clue_file) if clue_file.is_file() else {}
    refs = array(ROOT / "reports/fd7/historical_field_visibility.redacted.jsonl")
    old_selection = read(LOCAL / "fd1/chosen.json")
    historical_ids = {
        2: {x["case"]: sha(str(x["qid"]).encode()) for x in old_selection}
    }
    for number in (3, 5, 6):
        rows = read(ROOT / f"protocol/fd{number}/sample_manifest.redacted.json")[
            "cases"
        ]
        historical_ids[number] = {x["case"]: x["qid_sha256"] for x in rows}
    seen_q = set()
    states = {}
    audit = {}
    inventory = []
    public_intents = {}
    srcs = {}
    for st in (2, 3, 5, 6):
        stage = "fd" + str(st)
        home = LOCAL / stage
        arms = "A" if st == 5 else "O"
        for path in sorted(
            (home / "runs").glob(
                "new-*-O.json" if st == 6 else "*-" + arms + ".trajectory.json"
            )
        ):
            c = path.name.split("-")[1 if st == 6 else 0]
            qh = historical_ids[st][c]
            if qh in seen_q:
                continue
            seen_q.add(qh)
            caseinput = home / ("cases" if st == 6 else "runs") / (c + ".input.json")
            question = read(caseinput)["question"]
            lock(FD / "cases" / (c + ".input.json"), {"question": question})
            arm = "C" if c in ("F02", "F06") else "P" if c == "N03" else arms
            rid = ("new-" if st == 6 else "") + c + "-" + arm
            t = 2
            pre = c in ("T02", "T07", "F03", "F02", "N01")
            if pre:
                t = read(LOCAL / "fd7/cases" / (c + ".boundary.json"))["turns"] + 1
            if c == "T03":
                t = 6
            ident = rid + ("-d" if st == 6 else "-t") + f"{t:02d}"
            db = ledger6() if st == 6 else ledger(stage)
            f = home / "http" / (ident + ".request.json")
            req = read(f)
            assert db[ident]["request_sha256"] == filehash(f)
            wire = req["messages"]
            before = [m for m in wire if m["role"] == "assistant"]
            calls = [x for m in before for x in m.get("tool_calls", [])]
            replies = [m for m in wire if m["role"] == "tool"]
            assert calls and [x["id"] for x in calls] == [
                m["tool_call_id"] for m in replies
            ]
            assert all(x["function"]["name"] == "search" for x in calls)
            for k in range(1, t):
                i = rid + ("-d" if st == 6 else "-t") + f"{k:02d}"
                resp = home / "http" / (i + ".response.json")
                assert filehash(resp) == db[i].get(
                    "private_response_sha256", db[i].get("response_sha256")
                )
                got = read(resp)["choices"][0]["message"]
                assert got["tool_calls"] == before[k - 1]["tool_calls"]
            base = {
                "wire": wire,
                "turns": len(before),
                "used": len(calls),
                "last": calls[-1]["id"],
                "searches": len(calls),
                "schemas": req["tools"],
                "fixed": None,
                "request_sha256": filehash(f),
            }
            w = windows(base)
            base["seen"] = sorted({d for d, _, _, _ in w})
            assert w
            if pre:
                assert base["seen"] == sorted(
                    read(LOCAL / "fd7/cases" / (c + ".boundary.json"))["seen"]
                )
            lock(FD / "cases" / (c + ".boundary.json"), base)
            terms = []
            if c not in hints:
                rel = read(P / "blind_intents.lock.json")[c]["clues"]
                hints[c] = [question[slice(*x["chars"])] for x in rel]
                assert [sha(v.encode()) for v in hints[c]] == [x["sha256"] for x in rel]
            for s in hints[c]:
                i = question.casefold().find(s.casefold())
                if i >= 0:
                    terms.append(
                        {
                            "value": question[i : i + len(s)],
                            "from": "question",
                            "chars": [i, i + len(s)],
                        }
                    )
            if not terms:
                raise ValueError("Missing blind clue " + c)
            counts = Counter(d for d, _, _, _ in w)
            relevant = sorted(
                w,
                key=lambda x: (
                    -sum(t["value"].casefold() in x[1].casefold() for t in terms),
                    x[3],
                    x[2],
                ),
            )
            hist_id = next(
                (s["source_doc_sha256"] for s in refs if s["case"] == c), None
            )
            featured = (
                next((d for d, *_ in w if digest(d) == hist_id), None)
                if hist_id
                else None
            )
            if c == "F06":
                featured = str(
                    read(home / "retrievals/F06-C-u01.json")["docs"][4]["docid"]
                )
            doc1 = featured or relevant[0][0]
            frequent = sorted(w, key=lambda x: (-counts[x[0]], x[3], x[2]))
            order = list(
                dict.fromkeys(
                    [doc1, *[x[0] for x in frequent], *[x[0] for x in relevant]]
                )
            )
            docs = order[: 2 if c in ANCHORS else 1]
            check = order[:3]
            intent = {
                "case": c,
                "terms": terms,
                "docs": docs,
                "review": check,
                "known_anchor": bool(featured),
                "qid_sha256": qh,
                "question_sha256": sha(question.encode()),
            }
            lock(FD / "blind" / (c + ".json"), intent)
            public_intents[c] = {
                "intent_sha256": digest(intent),
                "clues": [
                    {
                        "from": x["from"],
                        "chars": x["chars"],
                        "sha256": sha(x["value"].encode()),
                    }
                    for x in terms
                ],
                "documents": [digest(x) for x in docs],
            }
            searchset = defaultdict(list)
            for p in sorted(
                (home / ("receipts" if st == 6 else "retrievals")).glob(
                    rid + ("-u*.json" if st >= 5 else "-s*.json")
                )
            ):
                rec = read(p)
                if not rec.get("docs"):
                    continue
                text = rec.get("tool_str", rec.get("text"))
                rendered = visible_docs(text)
                assert len(rendered) == 5
                if st < 6:
                    assert db[p.stem]["visible_sha256"] == sha(text.encode())
                else:
                    assert read(home / "ops" / p.name)["visible_sha256"] == sha(
                        text.encode()
                    )
                for n, d in enumerate(rendered, 1):
                    searchset[str(d["docid"])].append(
                        [p.stem, n, sha(d["snippet"].encode())]
                    )
            lock(FD / "blind" / (c + ".all-windows.json"), searchset)
            paths = (home / "runs").glob(
                "new-" + c + "-*.json" if st == 6 else c + "-*.trajectory.json"
            )
            variants = {}
            for p in sorted(paths):
                run = read(p)
                label = run.get("run", run.get("rid"))
                gr = (
                    home
                    / "scoring"
                    / (label + (".verified.json" if st == 6 else ".judgment.json"))
                )
                if not gr.exists():
                    continue
                variants[label] = {
                    "trajectory_sha256": filehash(p),
                    "grading_sha256": filehash(gr),
                    "historical_correct": read(gr).get("correct"),
                    "status": run.get("status"),
                    "asset_sha256": run.get("assets_sha256"),
                }
            states[c] = {
                "case": c,
                "qid_sha256": qh,
                "stage": stage,
                "arm": arm,
                "prefix_request": ident,
                "prefix_sha256": digest(wire),
                "request_sha256": filehash(f),
                "prior_operations": len(calls),
                "prior_decisions": len(before),
                "remaining_operations": 50 - len(calls),
                "remaining_decisions": 50 - len(before),
                "seen": len(base["seen"]),
                "windows": [[digest(d), i, j, sha(s.encode())] for d, s, i, j in w],
                "all_searches_windows_sha256": digest(searchset),
                "full_seen": len(searchset),
                "historical_runs": variants,
            }
            srcs[c] = {"stage": stage, "run": rid, "case": c, "qid_sha256": qh}
            audit[c] = {
                "primary_docs": [digest(d) for d in docs],
                "review_docs": [digest(d) for d in check],
                "prior_anchor_used": bool(featured),
            }
            inventory.append(
                {
                    "case": c,
                    "qid_sha256": qh,
                    "stage": stage,
                    "arm": arm,
                    "prefix_operations": len(calls),
                    "prefix_docs": len(base["seen"]),
                    "full_seen": len(searchset),
                    "selected_docs": len(docs),
                    "inspected_docs": len(check),
                    "historical_variants": len(variants),
                    "historical_correct": variants[rid]["historical_correct"],
                    "source": c == "T07",
                }
            )
    for st in (4, 7):
        home = LOCAL / f"fd{st}"
        items = []
        for p in sorted(
            (home / "runs").glob("*.trajectory.json" if st == 4 else "*.json")
        ):
            v = read(p)
            items.append(
                {
                    "case": v.get("case", p.stem.split("-")[0]),
                    "run": v.get("run", v.get("rid", p.stem)),
                    "sha256": filehash(p),
                    "status": v.get("status"),
                }
            )
        lock(P / f"fd{st}_historical_runs.json", items)
    lock(FD / "blind/sources.json", srcs)
    lock(P / "history.lock.json", states)
    historical_budgets(states)
    lock(P / "audit_selection.json", audit)
    lock(P / "blind_intents.lock.json", public_intents)
    table(R / "historical_inventory.csv", list(inventory[0]), inventory)
    print(
        "Historical questions",
        len(states),
        "primary instances",
        sum(len(x["primary_docs"]) for x in audit.values()),
        flush=True,
    )
