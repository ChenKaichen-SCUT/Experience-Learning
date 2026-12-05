"""Blind answer and evidence grading with this same local Qwen and genuine per-branch observations."""

import json
import re

from fd9_qwen_common import HISTORY, ORIGINAL, WORK, digest, dump, read, sha
from fd9_qwen_learn import chunks, message, structured
from fd9_qwen_model import Capacity, LocalFault
from fd9_qwen_schemas import EVID


def observations(r, root):
    seen = set()
    sources = []
    for o in r["ops"]:
        rec = read(root / "receipts" / (o["id"] + ".json"))
        assert o["visible_sha256"] == sha(rec["text"].encode())
        if not o["ok"]:
            continue
        if o["name"] == "search":
            items = [
                (j, None, str(d["docid"]), d["snippet"])
                for j, d in enumerate(rec["docs"], 1)
            ]
        elif o["name"] == "read_document":
            d = json.loads(rec["text"])
            items = [(None, d["page"], str(d["docid"]), d["text"])]
        else:
            continue
        for rank, page, doc, text in items:
            sig = (doc, sha(text.encode()))
            if not text or sig in seen:
                continue
            seen.add(sig)
            sources.append(
                {
                    "key": "w" + str(len(sources) + 1),
                    "text": text,
                    "doc": doc,
                    "rank": rank,
                    "page": page,
                    "step": o["step"],
                    "turn": o["turn"],
                    "event": o["id"],
                    "call_id": rec["request"]["call_id"],
                }
            )
    return sources


def corroborate(raw, lookup):
    found = []
    rejected = 0
    from fd4_tools import reader
    from fd9_score import source_range

    for w in raw.get("witnesses", []):
        k = w.get("key")
        q = w.get("quote")
        o = lookup.get(k)
        if not o or not isinstance(q, str) or len(q.strip()) < 4 or q not in o["text"]:
            rejected += 1
            continue
        src = reader()[0].get(o["doc"], "")
        span = source_range(src, q)
        if not span:
            rejected += 1
            continue
        found.append(
            {
                "key": k,
                "quote": q,
                "char_range": span,
                "role": w["role"],
                "event": o["event"],
                "rank": o["rank"],
                "page": o["page"],
                "turn": o["turn"],
                "step": o["step"],
                "doc_sha256": digest(o["doc"]),
            }
        )
    return found, rejected


def support(b, r, root, q, ref, alias, phase, final_messages=None):
    obs = observations(r, root)
    lookup = {o["key"]: o for o in obs}
    history = []
    drops = 0
    if not obs:
        return {
            "field": "unsupported",
            "relations": "uncertain",
            "witnesses": [],
            "chunks": [],
        }
    system = (ORIGINAL / "prompts/support.txt").read_text(encoding="utf8")

    def payload(items):
        return message(
            system,
            {
                "question": q,
                "reference": ref,
                "observations": [{"key": x["key"], "text": x["text"]} for x in items],
            },
        )

    try:
        whole = payload(obs)
        if (
            b.count(whole, schema=EVID) + b.config["minimum_output_space"] + 1
            <= b.context
        ):
            raw = structured(b, "support", alias + "-ev", whole, EVID, phase)
            found, drops = corroborate(raw, lookup)
        else:
            groups = []
            for o in obs:
                if not groups or groups[-1][0]["turn"] != o["turn"]:
                    groups.append([])
                groups[-1].append(o)

            def piece(items):
                return payload([o for g in items for o in g])

            parts = chunks(b, groups, piece, EVID)
            candidates = []
            for j, items in enumerate(parts, 1):
                raw = structured(
                    b, "evidence_chunk", alias + f"-ev{j:02}", piece(items), EVID, phase
                )
                local = {o["key"]: o for g in items for o in g}
                found, rej = corroborate(raw, local)
                drops += rej
                candidates.extend(found)
                history.append(
                    {
                        "block": j,
                        "seen_keys": list(local),
                        "verified": len(found),
                        "discarded": rej,
                        "response_sha256": digest(raw),
                    }
                )
            assert sum(len(z["seen_keys"]) for z in history) == len(obs)
            short = message(
                system,
                {
                    "question": q,
                    "reference": ref,
                    "observations": [
                        {"key": w["key"], "text": w["quote"]} for w in candidates
                    ],
                    "scope": "All chronological observation blocks were reviewed. Only locally verified excerpts were returned for the final review.",
                },
            )
            raw = structured(b, "support", alias + "-ev", short, EVID, phase)
            final_lookup = {w["key"] for w in candidates}
            extended, rej = corroborate(
                raw, {k: v for k, v in lookup.items() if k in final_lookup}
            )
            found = [
                w
                for w in extended
                if any(
                    x["key"] == w["key"] and w["quote"] in x["quote"]
                    for x in candidates
                )
            ]
            drops += rej + len(extended) - len(found)
    except (Capacity, LocalFault) as err:
        return {
            "field": "uncertain",
            "relations": "uncertain",
            "witnesses": [],
            "chunks": history,
            "fault": str(err),
        }
    roles = {w["role"] for w in found}
    field = raw["field"]
    rel = raw["relations"]
    if field == "supported" and "field" not in roles:
        field = "uncertain"
    if rel == "complete" and roles != {"relation", "field"}:
        rel = "uncertain"
    from fd9_qwen_context import visible_parts

    final_texts = {}
    for m in final_messages or []:
        if m["role"] != "tool":
            continue
        wire = m["content"]
        for _, d, _, text in visible_parts(wire):
            final_texts.setdefault(str(d), []).append(text)
        try:
            projected = json.loads(wire)
        except ValueError:
            continue
        if isinstance(projected, dict) and "history_projection" in projected:
            for item in projected["items"]:
                final_texts.setdefault(str(item["docid"]), []).append(
                    item["verbatim_prefix"]
                )
    for w in found:
        o = lookup[w["key"]]
        first = next(z for z in obs if w["quote"] in z["text"])
        w["first_observed"] = {
            k: first[k] for k in ("event", "step", "turn", "rank", "page")
        }
        first_doc = next(
            (z for z in obs if z["rank"] is not None and z["doc"] == o["doc"]), None
        )
        w["first_retrieved_doc"] = (
            {k: first_doc[k] for k in ("event", "step", "turn", "rank")}
            if first_doc
            else None
        )
        w["visible_on_final"] = (
            any(w["quote"] in t for t in final_texts.get(o["doc"], []))
            if final_messages is not None
            else None
        )
        w["quote_sha256"] = sha(w["quote"].encode())
    return {
        "field": field,
        "relations": rel,
        "witnesses": found,
        "chunks": history,
        "discarded_quotes": drops,
    }


def grade(b, r, historical=False):
    from fd2_upstream import evaluation
    from fd5_score import norm

    phase = "preflight" if historical else "grading"
    root = HISTORY if historical else WORK
    if not historical:
        sealed = read(WORK / "system/first-answers-sealed.json")
        assert len(sealed["runs"]) == 96 and r["run"] in sealed["runs"]
    else:
        assert r["case"].startswith("S")
    alias = "qwen-cal-" + r["run"] if historical else r["run"]
    dest = WORK / "scoring" / (alias + ".verified.json")
    if dest.exists():
        v = read(dest)
        assert v["trajectory_sha256"] == digest(r)
        return v
    q = read(root / "cases" / (r["case"] + ".input.json"))["question"]
    ref = read(root / "scoring" / (r["case"] + ".gold.json"))["target"]
    wire = None
    if (
        not historical
        and r["decisions"]
        and r["status"] in ("completed", "budget_final", "context_final")
        and r["final"].strip()
    ):
        last = r["decisions"][-1]["id"]
        wire = read(WORK / "http" / (last + ".request.json"))["messages"]
    v = support(b, r, root, q, ref, alias, phase, wire)
    correct = None
    method = "technical_unknown"
    abstained = False
    if (
        r["status"] in ("completed", "budget_final", "context_final")
        and r["final"].strip()
    ):
        ans = evaluation("answer_extract").extract_exact_answer(r["final"])
        if ans is not None and norm(ans) == norm(ref):
            correct = True
            method = "normalized_exact"
        else:
            judge = evaluation("judge")
            prompt = judge.render_grader_prompt(
                question=q, response=r["final"], correct_answer=ref
            )
            try:
                from fd9_qwen_actor import ordinary

                data = b.generate(
                    "judge",
                    alias + "-judge",
                    [{"role": "user", "content": prompt}],
                    phase=phase,
                )
                out, finish = ordinary(data["choices"][0])
                j = judge.parse_judge_response(out["content"])
                if not j["parse_error"] and finish == "stop":
                    correct = j["correct"]
                    method = "local_official_BCP_judge"
                    abstained = correct is False and bool(
                        re.fullmatch(
                            r"(?is)(?:unknown|undetermined|unavailable|not (?:found|specified|determined)|unable to determine|cannot determine|no answer|n/?a|unconfirmed)[.! ]*",
                            str(ans or j.get("extracted_final_answer") or "").strip(),
                        )
                    )
                    if correct is False and not ans and not abstained:
                        abstained = bool(
                            re.search(
                                r"(?im)^\s*(?:exact answer\s*:\s*)?(?:I (?:could not|cannot|can.t|was unable to)|(?:unable|not possible) to) (?:determine|identify|verify|find|establish)\b",
                                r["final"],
                            )
                        )
            except (Capacity, LocalFault):
                pass
    return dump(
        dest,
        {
            "run": r["run"],
            "case": r["case"],
            "trajectory_sha256": digest(r),
            "method": method,
            "correct": correct,
            "explicit_abstention": abstained,
            **v,
        },
    )


CALIBRATION = (
    "S03-r1",
    "S10-r1",
    "S10-r2",
    "S28-r2",
    "S02-r1",
    "S29-r1",
    "S01-r1",
    "S18-r1",
)


def calibrate(b):
    rows = []
    for i in CALIBRATION:
        r = read(HISTORY / "runs" / (i + ".json"))
        old = read(HISTORY / "scoring" / (i + ".verified.json"))
        new = grade(b, r, True)
        rows.append(
            {
                "source": i,
                "historical": {k: old[k] for k in ("correct", "field", "relations")},
                "local": {k: new[k] for k in ("correct", "field", "relations")},
                "method": new["method"],
                "chunked": bool(new["chunks"]),
            }
        )
        print("local reviewer calibration", i, flush=True)
    return dump(WORK / "system/grader-calibration.json", rows)
