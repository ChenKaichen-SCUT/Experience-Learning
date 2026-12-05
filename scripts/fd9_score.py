"""Preregistered FD8-compatible grading using only each branch's source material."""

import json
import re
import threading

from fd2_upstream import evaluation
from fd4_tools import reader
from fd5_score import norm as grade_norm
from fd9_common import FD, P, digest, gold, lock, norm, question, read, sha

corpus_lock = threading.RLock()


def blocks(run):
    out = []
    seen = set()
    for op in run["ops"]:
        if not op["ok"]:
            continue
        rec = read(FD / "receipts" / (op["id"] + ".json"))
        if op["name"] == "search":
            records = [
                (i, str(d["docid"]), d["snippet"]) for i, d in enumerate(rec["docs"], 1)
            ]
            page = None
        elif op["name"] == "read_document":
            body = json.loads(rec["text"])
            page = body["page"]
            records = [(None, str(body["docid"]), body["text"])]
        else:
            continue
        for rank, doc, text in records:
            if not text:
                continue
            key = (doc, sha(text.encode()))
            if key in seen:
                continue
            seen.add(key)
            out.append(
                {
                    "key": op["id"] + (f"-r{rank}" if rank else ""),
                    "kind": op["name"],
                    "doc": doc,
                    "text": text,
                    "rank": rank,
                    "page": page,
                    "step": op["step"],
                    "turn": op["turn"],
                }
            )
    return out


def source_range(source, quote):
    i = source.find(quote)
    if i >= 0:
        return [i, i + len(quote)]
    m = re.search(r"\s+".join(map(re.escape, quote.split())), source)
    return list(m.span()) if m else None


def evidence(r, ref):
    from fd7_control import TransportUnknown, call, payload

    obs = blocks(r)
    labels = {f"w{i}": b for i, b in enumerate(obs, 1)}
    if not obs:
        return {"field": "unsupported", "relations": "uncertain", "witnesses": []}
    data = {
        "question": question(r["case"]),
        "reference": ref,
        "observations": [{"key": k, "text": b["text"]} for k, b in labels.items()],
    }
    req = payload(
        [
            {
                "role": "system",
                "content": (P / "prompts/support.txt").read_text(encoding="utf8"),
            },
            {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
        ],
        json_mode=True,
    )
    try:
        z = call(
            "evidence-" + r["run"],
            "support",
            req,
            run=r["run"],
            case=r["case"],
            arm=r["arm"],
            phase="grade-" + r["phase"],
        )
    except TransportUnknown:
        from fd9_common import ledger_rows

        if any(x["status"] in ("unsettled", "reserved") for x in ledger_rows()):
            raise
        return {
            "field": "uncertain",
            "relations": "uncertain",
            "witnesses": [],
            "fault": "technical",
        }
    v = json.loads(z["choices"][0]["message"]["content"])
    lock(FD / "scoring" / (r["run"] + ".support.json"), v)
    found = []
    for w in v.get("witnesses", []):
        if not isinstance(w, dict):
            continue
        q = w.get("quote")
        role = w.get("role")
        if not isinstance(q, str) or not q.strip() or role not in ("field", "relation"):
            continue
        b = labels.get(w.get("key"))
        if b is None or q not in b["text"]:
            b = next((o for o in obs if q in o["text"]), None)
        if b is None:
            continue
        with corpus_lock:
            src = reader()[0].get(b["doc"])
        if src is None:
            continue
        span = source_range(src, q)
        if span is None:
            continue
        idx = b["text"].index(q)
        first = next(
            o for o in obs if o["doc"] == b["doc"] and norm(q) in norm(o["text"])
        )
        found.append(
            {
                "key": b["key"],
                "kind": b["kind"],
                "doc_sha256": digest(b["doc"]),
                "source_chars": span,
                "within": [idx, idx + len(q)],
                "quote_sha256": sha(q.encode()),
                "role": role,
                "observation_sha256": sha(b["text"].encode()),
                "first": {
                    k: first[k] for k in ("key", "kind", "turn", "step", "rank", "page")
                },
            }
        )
    roles = {w["role"] for w in found}
    field = v.get("field")
    rel = v.get("relations")
    return {
        "field": field
        if field in ("uncertain", "unsupported")
        or field == "supported"
        and "field" in roles
        else "uncertain",
        "relations": rel
        if rel in ("partial", "uncertain")
        or rel == "complete"
        and {"field", "relation"} <= roles
        else "uncertain",
        "witnesses": found,
    }


def grade(r):
    from fd7_control import TransportUnknown, call, payload
    from fd9_common import ledger_rows

    ref = gold(r["case"])
    dest = FD / "scoring" / (r["run"] + ".verified.json")
    if dest.exists():
        v = read(dest)
        assert v["trajectory_sha256"] == digest(r)
        return v
    ev = evidence(r, ref)
    correct = None
    method = "technical_unknown"
    abstained = False
    if r["status"] in ("completed", "budget_final") and r["final"].strip():
        ans = evaluation("answer_extract").extract_exact_answer(r["final"])
        if ans is not None and grade_norm(ans) == grade_norm(ref):
            correct = True
            method = "normalized_exact"
        else:
            jp = evaluation("judge")
            req = jp.render_grader_prompt(
                question=question(r["case"]), response=r["final"], correct_answer=ref
            )
            try:
                d = call(
                    "grade-" + r["run"],
                    "grade",
                    payload([{"role": "user", "content": req}]),
                    run=r["run"],
                    case=r["case"],
                    arm=r["arm"],
                    phase="grade-" + r["phase"],
                )
                judged = jp.parse_judge_response(
                    d["choices"][0]["message"].get("content") or ""
                )
                if not judged["parse_error"]:
                    correct = judged["correct"]
                    method = "isolated_BCP_grader"
                    abstained = correct is False and bool(
                        re.fullmatch(
                            r"(?is)(?:unknown|undetermined|unavailable|not (?:found|specified|determined)|unable to determine|cannot determine|no answer|n/?a|unconfirmed)[.! ]*",
                            str(
                                ans or judged.get("extracted_final_answer") or ""
                            ).strip(),
                        )
                    )
                    if correct is False and not abstained and not ans:
                        abstained = bool(
                            re.search(
                                r"(?im)^\s*(?:exact answer\s*:\s*)?(?:I (?:could not|cannot|can.t|was unable to)|(?:unable|not possible) to) (?:determine|identify|verify|find|establish)\b",
                                r["final"],
                            )
                        )
            except TransportUnknown:
                if any(x["status"] in ("unsettled", "reserved") for x in ledger_rows()):
                    raise
    return lock(
        dest,
        {
            "run": r["run"],
            "case": r["case"],
            "arm": r["arm"],
            "correct": correct,
            "method": method,
            "explicit_abstention": abstained,
            "trajectory_sha256": digest(r),
            **ev,
        },
    )


def choose(runs, grades):
    good = [
        r
        for r, g in zip(runs, grades)
        if g["correct"] is True and g["field"] == "supported"
    ]
    if not good:
        return None, []
    gs = {g["run"]: g for g in grades}
    ref = min(
        good,
        key=lambda r: (
            gs[r["run"]]["relations"] != "complete",
            r["operations"],
            r["turns"],
            r["rep"],
        ),
    )
    return ref, [r for r, g in zip(runs, grades) if g["correct"] is False]


def reserve(rows):
    return (
        sum(r["wrong"] > 0 for r in rows) < 8
        or sum(r["wrong"] > 0 and r["supported_correct"] > 0 for r in rows) < 6
    )
