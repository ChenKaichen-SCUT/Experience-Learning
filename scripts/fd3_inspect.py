"""Index real wire decisions without revealing final answers, references or private reasoning."""

import argparse
import json
from collections import defaultdict

from common import canonical, dump, jsonl, read, sha
from fd3_control import rows
from fd3_paths import FD, REPORT


def doc_key(value):
    return "d-" + sha(("FD3-visible-doc|" + str(value)).encode())[:16]


def locator(receipt, rank, pattern=None):
    """Give a byte-addressable real window; the private matching phrase is never exported."""
    import re

    doc = read(FD / "retrievals" / (receipt + ".json"))["docs"][rank - 1]
    text = doc["snippet"]
    if pattern:
        match = re.search(pattern, text, re.I | re.S)
        if match is None:
            raise ValueError("Private evidence phrase did not match the cited window")
        begin, end = match.span()
    else:
        begin, end = 0, len(text)
    return {
        "receipt": receipt,
        "rank": rank,
        "doc": doc_key(doc["docid"]),
        "window_sha256": sha(text.encode()),
        "byte_range_utf8": [len(text[:begin].encode()), len(text[:end].encode())],
    }


def index_run(case, arm, private=False):
    http = [
        r
        for r in rows("http")
        if r.get("case") == case
        and r.get("arm") == arm
        and r["purpose"] in ("actor", "terminal")
    ]
    searches = [
        r for r in rows("search") if r.get("case") == case and r.get("arm") == arm
    ]
    batches = defaultdict(list)
    for s in searches:
        batches[s["turn"]].append(s)
    out = []
    by_hash = {}
    # Force inclusion of prefix windows when evaluating a continuation's novelty.
    for r in http:
        request = FD / "http" / (r["id"] + ".request.json")
        if not request.exists():
            continue
        req = read(request)
        messages = req["messages"]
        from fd2_retrieve import visible_docs

        before = set()
        actual_before = 0
        for m in messages:
            if m["role"] == "tool" and not m["content"].startswith(
                ("(", "[tool_error]", "ERROR:")
            ):
                actual_before += 1
                for d in visible_docs(m["content"]):
                    before.add(sha(d["snippet"].encode()))
        number = r.get("turn", "closing")
        acts = []
        for s in batches[number]:
            qfile = FD / "retrievals" / (s["id"] + ".json")
            item = {
                "receipt": s["id"],
                "search": int(s["id"].rsplit("-s", 1)[-1]),
                "status": s["status"],
                "query_sha256": s["query_sha256"],
                "windows": [],
            }
            if qfile.exists():
                raw = read(qfile)
                item["visible_sha256"] = s["visible_sha256"]
                if private:
                    item["query"] = raw["query"]
                for rank, d in enumerate(raw["docs"], 1):
                    h = sha(d["snippet"].encode())
                    w = {
                        "rank": rank,
                        "doc": doc_key(d["docid"]),
                        "window_sha256": h,
                        "score": d["score"],
                        "before_generation": h in before,
                        "earliest_in_logged_run": by_hash.setdefault(
                            h, [s["id"], rank]
                        ),
                        "utf8_bytes": len(d["snippet"].encode()),
                    }
                    if private:
                        w["text"] = d["snippet"]
                    item["windows"].append(w)
            acts.append(item)
        base = messages[:-1] if r.get("checkpoint_seen") else messages
        proposals=[]
        response=FD/"http"/(r["id"]+".response.json")
        unmatched=list(acts)
        if response.is_file():
            choices=read(response).get("choices") or []
            for call in (choices[0]["message"].get("tool_calls") or []) if choices else []:
                try:q=json.loads(call["function"]["arguments"]).get("query")
                except (ValueError,TypeError):q=None
                h=sha(q.encode()) if isinstance(q,str) else None
                match=next((a for a in unmatched if a["query_sha256"]==h),None)
                if match:unmatched.remove(match)
                proposals.append({"tool_id_sha256":sha(str(call.get("id","")).encode()),"query_sha256":h,
                                  "executed_receipt":match["receipt"] if match else None})
        out.append(
            {
                "case": case,
                "arm": arm,
                "turn": number,
                "decision_id": r["id"],
                "prefix_sha256": sha(canonical(base)),
                "private_request": ".local/fd3/http/" + request.name,
                "request_sha256": r["request_sha256"],
                "response_sha256": r.get("private_response_sha256"),
                "distinct_visible_before": len(before),
                "search_before": actual_before,
                "proposed_tool_calls":proposals,
                "repair_at_this_step": bool(r.get("checkpoint_seen")),
                "model_status": r["status"],
                "finish_reason": r.get("finish_reason"),
                "batch_generated_before_any_of_its_returns": True,
                "actions": acts,
            }
        )
    return out


def select_states(events):
    actionable = [e for e in events if e["actions"]]
    if not actionable:
        return []
    picked = [actionable[0]]
    if len(actionable) > 1:
        picked.append(actionable[1])
    if len(actionable) > 3:
        middle = actionable[2:-1]

        def repeats(e):
            windows = [w for a in e["actions"] for w in a["windows"]]
            return (
                sum(w["before_generation"] for w in windows) / max(1, len(windows)),
                -e["turn"],
            )

        picked.append(max(middle, key=repeats))
    if actionable[-1] not in picked:
        picked.append(actionable[-1])
    return sorted(picked, key=lambda e: e["turn"])


def inspect():
    all_events = []
    for p in sorted((FD / "runs").glob("*.trajectory.json")):
        case, arm = p.name.split(".")[0].split("-")
        events = index_run(case, arm, private=True)
        dump(
            FD / "review" / (case + "-" + arm + ".blind.json"),
            {
                "case": case,
                "arm": arm,
                "question": read(FD / "runs" / (case + ".input.json"))["question"],
                "selected_turns": [e["turn"] for e in select_states(events)],
                "events": events,
            },
        )
        for e in events:
            for a in e["actions"]:
                a.pop("query", None)
                for w in a["windows"]:
                    w.pop("text", None)
        all_events.extend(events)
    jsonl(REPORT / "decision_events.redacted.jsonl", all_events)


def show(case, arm, turns=None, terms=None, limit=140, rank_limit=3):
    packet = read(FD / "review" / (case + "-" + arm + ".blind.json"))
    choice = turns or packet["selected_turns"]
    for e in packet["events"]:
        if e["turn"] not in choice:
            continue
        print("TURN", e["turn"], "previous searches", e["search_before"])
        for a in e["actions"]:
            print(a["receipt"], a.get("query", ""))
            for w in a["windows"]:
                if terms:
                    import re

                    match = re.search(terms, w["text"], re.I)
                    if not match:
                        continue
                    pos = max(0, match.start() - limit // 4)
                else:
                    if w["rank"] > rank_limit:
                        continue
                    pos = 0
                print(
                    w["rank"],
                    w["doc"],
                    w["window_sha256"][:8],
                    w["text"][pos : pos + limit].replace("\n", " "),
                )


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--case")
    a.add_argument("--arm", default="O")
    a.add_argument("--turns", nargs="+", type=int)
    a.add_argument("--terms")
    a.add_argument("--limit", type=int, default=140)
    a.add_argument("--rank-limit", type=int, default=3)
    args = a.parse_args()
    if args.case:
        show(args.case, args.arm, args.turns, args.terms, args.limit, args.rank_limit)
    else:
        inspect()
