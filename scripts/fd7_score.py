"""Score outside all acting/learning contexts. Authenticate evidence witnesses against visible returns."""

import asyncio
import json

from common import sha
from fd2_upstream import evaluation
from fd5_retrieve import visible_docs
from fd5_score import norm
from fd7_control import call, payload
from fd7_paths import FD, LOCAL, P, digest, immutable, read
from fd7_cases import begin, get_input


def blocks(run):
    b = begin(run["case"])
    out = []
    by_text = {}

    def put(text, key, doc=None, kind="search", accesses=()):
        if not isinstance(text, str) or not text.strip():
            return
        h = sha(text.encode())
        if h in by_text:
            return
        by_text[h] = key
        out.append(
            {
                "key": key,
                "text": text,
                "doc": doc,
                "kind": kind,
                "accesses": list(accesses),
            }
        )

    def parse(text, key):
        try:
            docs = visible_docs(text)
            if all(isinstance(z, dict) and "snippet" in z for z in docs):
                for i, d in enumerate(docs, 1):
                    put(d["snippet"], key + f"-r{i}", str(d["docid"]))
                return
        except (AttributeError, TypeError, ValueError):
            pass
        try:
            d = json.loads(text)
            if "text" in d:
                put(d["text"], key, str(d.get("docid")), "read")
        except (TypeError, ValueError):
            pass

    def add_value(value, key, kind, access):
        if isinstance(value, (list, dict)):
            items = value.values() if isinstance(value, dict) else value
            for index, item in enumerate(items, 1):
                add_value(item, f"{key}.{index}", kind, access)
        elif value is not None:
            put(
                value if isinstance(value, str) else json.dumps(value),
                key,
                None,
                kind,
                access,
            )

    for i, m in enumerate((m for m in b["wire"] if m["role"] == "tool"), 1):
        ref = b.get("prefix_receipts", {}).get(str(i))
        if ref and ref["implementation"] in ("generated", "transient_python"):
            rec = read(LOCAL / "fd6/receipts" / (ref["id"] + ".json"))
            if rec["ok"]:
                add_value(
                    json.loads(rec["text"]).get("result"),
                    f"p{i}",
                    ref["name"],
                    [v["id"] for v in rec.get("accesses", []) if v["allowed"]],
                )
        else:
            parse(m["content"], f"p{i}")
    for x in run["ops"]:
        r = read(FD / "receipts" / (x["id"] + ".json"))
        if not r["ok"]:
            continue
        key = "u" + str(x["step"])
        if x["name"] == "search" or (
            x["name"] == "read_document" and x.get("implementation") != "generated"
        ):
            parse(r["text"], key)
        else:
            got = json.loads(r["text"]).get("result")

            access = [a["id"] for a in r.get("accesses", []) if a["allowed"]]
            add_value(got, key, x["name"], access)
    return out


def verdict(run):
    case = run["case"]
    final = run["final"]
    rid = run["run"]
    gold_case = "F04" if case == "F04F" else case
    ref = read(FD / "scoring" / (gold_case + ".gold.json"))["target"]
    base = {
        "run": rid,
        "trajectory_sha256": digest(run),
        "correct": None,
        "method": "technical_or_contract_unknown",
        "compatibility": None,
        "compatible_method": "unavailable",
        "abstained": False,
        "field": "unknown",
        "relations": "unknown",
        "witnesses": [],
    }
    if run["status"] == "abstention":
        return {
            **base,
            "correct": False,
            "abstained": True,
            "method": "visible_abstention",
        }
    if run["status"] not in ("completed", "budget_final"):
        if (
            case in ("F04", "F05")
            and run["decisions"]
            and run["decisions"][-1]["fixed"]
        ):
            old = LOCAL / "fd5"
            previous = read(old / "runs" / (case + "-B.trajectory.json"))
            if run["upstream"] and previous["final_text"] == run["upstream"]:
                base.update(
                    compatibility=read(old / "scoring" / (case + "-B.judgment.json"))[
                        "correct"
                    ],
                    compatible_method="identical_saved_upstream_grade",
                )
        if case == "N02" and run["decisions"] and run["decisions"][-1]["fixed"]:
            prev = read(LOCAL / "fd6/runs/new-N02-P.json")
            if run["upstream"] == prev["upstream"]:
                old = read(LOCAL / "fd6/scoring/new-N02-P.verified.json")
                base.update(
                    compatibility=old["compatibility"],
                    compatible_method="identical_saved_upstream_grade",
                )
        if base["compatibility"] is None and run["upstream"]:
            extracted = evaluation("answer_extract").extract_exact_answer(
                run["upstream"]
            )
            if extracted is not None and norm(extracted) == norm(ref):
                base.update(
                    compatibility=True,
                    compatible_method="local_upstream_field_exact_only",
                )
        return base
    extract = evaluation("answer_extract").extract_exact_answer(final)
    if extract is not None and norm(extract) == norm(ref):
        base.update(correct=True, method="normalized_exact")
    else:
        judge = evaluation("judge")
        prompt = judge.render_grader_prompt(
            question=get_input(case), response=final, correct_answer=ref
        )
        d = call(
            "grade-" + rid,
            "grade",
            payload([{"role": "user", "content": prompt}]),
            run=rid,
            case=case,
            arm=run["arm"],
            phase="scoring",
        )
        j = judge.parse_judge_response(d["choices"][0]["message"].get("content") or "")
        if not j["parse_error"]:
            base.update(correct=j["correct"], method="isolated_BCP_grader")
    if final == run["upstream"]:
        base.update(compatibility=base["correct"], compatible_method=base["method"])
    obs = blocks(run)
    data = {
        "question": get_input(case),
        "reference": ref,
        "submitted": final,
        "observations": [{"key": o["key"], "text": o["text"]} for o in obs],
    }
    msgs = [
        {
            "role": "system",
            "content": (P / "prompts/support.txt").read_text(encoding="utf8"),
        },
        {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
    ]
    d = call(
        "support-" + rid,
        "support",
        payload(msgs, json_mode=True),
        run=rid,
        case=case,
        arm=run["arm"],
        phase="evidence",
    )
    review = json.loads(d["choices"][0]["message"]["content"])
    immutable(FD / "scoring" / (rid + ".support.private.json"), review)
    by_key = {o["key"]: o for o in obs}
    for witness in review.get("witnesses", []):
        o = by_key.get(witness.get("key"))
        quote = witness.get("quote")
        role = witness.get("role")
        if (
            not isinstance(quote, str)
            or not quote.strip()
            or role not in ("field", "relation")
        ):
            continue
        relocated = False
        if not o or quote not in o["text"]:
            o = next((v for v in obs if quote in v["text"]), None)
            if not o:
                continue
            relocated = True
        at = o["text"].find(quote)
        if at < 0:
            continue
        source = o["doc"]
        span = None
        if o["accesses"] or o["kind"] not in ("search", "read"):
            from fd4_tools import reader

            for did in o["accesses"]:
                text = reader()[0].get(did)
                pos = text.find(quote)
                if pos >= 0:
                    source = did
                    span = [pos, pos + len(quote)]
                    break
            if source is None:
                continue
        earliest = next((v["key"] for v in obs if quote in v["text"]), o["key"])
        base["witnesses"].append(
            {
                "key": o["key"],
                "earliest": earliest,
                "role": role,
                "kind": o["kind"],
                "relocated_by_exact_match": relocated,
                "doc_sha256": digest(source),
                "observation_sha256": sha(o["text"].encode()),
                "within": [at, at + len(quote)],
                "source_chars": span,
                "quote_sha256": sha(quote.encode()),
            }
        )
    roles = {x["role"] for x in base["witnesses"]}
    field = review.get("field", "uncertain")
    rel = review.get("relations", "uncertain")
    base.update(
        field=field
        if field in ("unsupported", "uncertain")
        or (field == "supported" and "field" in roles)
        else "uncertain",
        relations=rel
        if rel in ("partial", "uncertain")
        or (rel == "complete" and "relation" in roles)
        else "uncertain",
        abstained=review.get("abstained") is True and base["correct"] is False,
    )
    return base


def score(run):
    out = FD / "scoring" / (run["run"] + ".verified.json")
    if out.exists():
        old = read(out)
        assert old["trajectory_sha256"] == digest(run)
        return old
    return immutable(out, verdict(run))


async def scored(run):
    return await asyncio.to_thread(score, run)


def feedback(grade):
    return {k: grade[k] for k in ("correct", "field", "relations", "abstained")}
