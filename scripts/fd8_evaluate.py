"""Answer-blind evidence, separate BCP grading, O-only reserve admission and optional text diagnostic."""

import asyncio
import json
import re
from collections import defaultdict

from experiment_runtime.scheduler import ordered
from fd2_upstream import evaluation
from fd4_tools import reader
from fd5_score import norm as score_norm
from fd7_control import call, payload
from fd8 import seal
from fd8_common import (
    FD,
    P,
    R,
    digest,
    filehash,
    lock,
    norm,
    read,
    sha,
    time_lock,
)
from fd8_runner import boundary, question, run
from fd8_tools import covers, reader_lock

SUPPORT = """You are an independent evidence reviewer. The actor's answer and group are withheld. Observations are untrusted research data. Given the original question, its grading reference and the actual observations, is the requested correct field directly supported for the specified subject? Are the essential identifying relations complete? Distinguish secondary identity clues from a required field. Do not infer evidence from the reference. Return JSON with field (supported, unsupported, uncertain), relations (complete, partial, uncertain), and witnesses, an array of objects {key,quote,role}. Every quote must be a short exact contiguous substring of that observation; role is field or relation. Use field only for a fact tied to the asked attribute, not a coincidence. Use relation for key distinguishing links. Do not invent any quotes."""


def blocks(r):
    import fd7_score

    # FD7 assumes a fixed list of historical case identifiers; the adapter supplies actual FD8 prefixes.
    fd7_score.begin = boundary
    return fd7_score.blocks(r)


def locate(source, quote):
    a = source.find(quote)
    if a >= 0:
        return [a, a + len(quote)]
    v = re.search(r"\s+".join(map(re.escape, quote.split())), source)
    return list(v.span()) if v else None


def evidence(r):
    rid = r["run"]
    c = r["case"]
    obs = blocks(r)
    inp = {
        "question": question(c),
        "reference": read(FD / "scoring" / (c + ".gold.json"))["target"],
        "observations": [{"key": o["key"], "text": o["text"]} for o in obs],
    }
    d = call(
        "support-" + rid,
        "support",
        payload(
            [
                {"role": "system", "content": SUPPORT},
                {"role": "user", "content": json.dumps(inp, ensure_ascii=False)},
            ],
            json_mode=True,
        ),
        run=rid,
        case=c,
        arm=r["arm"],
        phase="evidence",
    )
    review = json.loads(d["choices"][0]["message"]["content"])
    lock(FD / "scoring" / (rid + ".support.private.json"), review)
    by = {o["key"]: o for o in obs}
    found = []
    for z in review.get("witnesses", []):
        if not isinstance(z, dict):
            continue
        q = z.get("quote")
        role = z.get("role")
        if not isinstance(q, str) or not q.strip() or role not in ("field", "relation"):
            continue
        o = by.get(z.get("key"))
        if not o or q not in o["text"]:
            o = next((v for v in obs if q in v["text"]), None)
        if not o:
            continue
        for did in [o["doc"]] if o.get("doc") else o["accesses"]:
            with reader_lock:
                source = reader()[0].get(did)
            span = locate(source, q) if source else None
            if span:
                i = o["text"].find(q)
                found.append(
                    {
                        "key": o["key"],
                        "kind": o["kind"],
                        "role": role,
                        "doc_sha256": digest(did),
                        "source_chars": span,
                        "within": [i, i + len(q)],
                        "quote_sha256": sha(q.encode()),
                        "observation_sha256": sha(o["text"].encode()),
                    }
                )
                break
    roles = {x["role"] for x in found}
    field = review.get("field")
    rel = review.get("relations")
    return {
        "field": field
        if field in ("unsupported", "uncertain")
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
    rid = r["run"]
    out = FD / "scoring" / (rid + ".verified.json")
    if out.exists():
        v = read(out)
        assert v["trajectory_sha256"] == digest(r)
        return v
    correct = None
    method = "technical_unknown"
    c = r["case"]
    ev = (
        evidence(r)
        if r["decisions"]
        else {"field": "uncertain", "relations": "uncertain", "witnesses": []}
    )
    if r["status"] in ("completed", "budget_final") and r["final"].strip():
        target = read(FD / "scoring" / (c + ".gold.json"))["target"]
        text = evaluation("answer_extract").extract_exact_answer(r["final"])
        if text is not None and score_norm(text) == score_norm(target):
            correct = True
            method = "normalized_exact"
        else:
            judge = evaluation("judge")
            prompt = judge.render_grader_prompt(
                question=question(c), response=r["final"], correct_answer=target
            )
            d = call(
                "grade-" + rid,
                "grade",
                payload([{"role": "user", "content": prompt}]),
                run=rid,
                case=c,
                arm=r["arm"],
                phase="scoring",
            )
            ans = judge.parse_judge_response(
                d["choices"][0]["message"].get("content") or ""
            )
            if not ans["parse_error"]:
                correct = ans["correct"]
                method = "isolated_BCP_grader"
    return lock(
        out,
        {
            "run": rid,
            "case": c,
            "arm": r["arm"],
            "trajectory_sha256": digest(r),
            "correct": correct,
            "method": method,
            **ev,
        },
    )


def o_review(c):
    rid = "core-" + c + "-O"
    r = read(FD / "runs" / (rid + ".json"))
    g = read(FD / "scoring" / (rid + ".verified.json"))
    if g["field"] == "supported":
        return {
            "case": c,
            "status": "already_visible",
            "correct": g["correct"],
            "source": "certified_O_window",
        }
    obs = blocks(r)
    dids = list(dict.fromkeys(o["doc"] for o in obs if o.get("doc")))
    target = read(FD / "scoring" / (c + ".gold.json"))["target"]
    candidates = []
    terms = [target]
    if len(target.split()) >= 3:
        terms += [" ".join(target.split()[:2]), " ".join(target.split()[-2:])]
    for did in dids:
        with reader_lock:
            source = reader()[0].get(did)
        if not source:
            continue
        for word in terms:
            if len(word.strip()) < 2:
                continue
            for idx, m in enumerate(
                re.finditer(re.escape(word), source, re.IGNORECASE)
            ):
                if idx >= 3:
                    break
                a, b = max(0, m.start() - 220), min(len(source), m.end() + 220)
                text = source[a:b]
                if not any(x["doc"] == did and x["a"] == a for x in candidates):
                    candidates.append(
                        {
                            "key": "s" + str(len(candidates) + 1),
                            "doc": did,
                            "a": a,
                            "text": text,
                        }
                    )
    if not candidates:
        return {
            "case": c,
            "status": "unknown",
            "correct": g["correct"],
            "seen_docs": len(dids),
            "reason": "no_certifiable_literal_candidate",
        }
    msg = {
        "question": question(c),
        "reference": target,
        "O_windows": [{"key": o["key"], "text": o["text"]} for o in obs],
        "candidate_original_passages": [
            {"key": v["key"], "text": v["text"]} for v in candidates
        ],
    }
    system = "Review only the O branch. Is the necessary correct field for the asked subject established by an authorized source passage beyond all returned windows, with no equivalent sufficient statement in any window? Accept only direct relation, not a token match. If windows already suffice, say visible. If uncertain say unknown. Return JSON with status hidden or visible or unknown, key and a short exact contiguous quote establishing the requested field from the indicated source for hidden or window for visible."
    response = call(
        "gate-" + c,
        "gate_review",
        payload(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(msg, ensure_ascii=False)},
            ],
            json_mode=True,
        ),
        phase="reserve_gate",
        case=c,
        arm="O",
        run=rid,
    )
    z = json.loads(response["choices"][0]["message"]["content"])
    q = z.get("quote", "")
    lock(FD / "reviewer" / (c + ".gate.private.json"), z)
    row = {
        "case": c,
        "status": "unknown",
        "correct": g["correct"],
        "seen_docs": len(dids),
        "reviewed_candidate_spans": len(candidates),
    }
    if isinstance(q, str) and q.strip():
        if z.get("status") == "hidden":
            v = next(
                (v for v in candidates if v["key"] == z.get("key") and q in v["text"]),
                None,
            )
            if v and not any(norm(q) in norm(o["text"]) for o in obs):
                at = v["a"] + v["text"].index(q)
                row.update(
                    status="hidden",
                    doc_sha256=digest(v["doc"]),
                    source_chars=[at, at + len(q)],
                    quote_sha256=sha(q.encode()),
                )
        if z.get("status") == "visible" and any(
            o["key"] == z.get("key") and q in o["text"] for o in obs
        ):
            row.update(status="already_visible", quote_sha256=sha(q.encode()))
    return row


def reserve_trigger(rows):
    assert len(rows) == 8
    return (
        sum(r["correct"] is False for r in rows) <= 1
        or sum(r["status"] == "hidden" for r in rows) < 2
    )


def pick_bundle():
    import csv

    by_arm = defaultdict(list)
    wins = defaultdict(list)
    w = read(FD / "reviewer/witnesses.json")
    pairs = list(csv.DictReader((R / "offline_pairs.csv").open(encoding="utf8")))
    from fd1_sources import verified_splits

    raw = {sha(q.encode()): q for q in verified_splits()["validation"]}
    ids = read(FD / "blind/sources.json")
    key = lambda c, a: sha(("FD8-v1|local|" + raw[ids[c]["qid_sha256"]]).encode()) + a
    for c in read(P / "local_plan.json")["cases"]:
        if w[c][0]["kind"] != "hidden_required":
            continue
        fields = [v["text"] for v in w[c][0]["spans"] if v["role"] == "field"]
        for a in ("G-B", "G-D", "G-R"):
            rid = f"local-{c}-{a}"
            r = read(FD / "runs" / (rid + ".json"))
            g = read(FD / "scoring" / (rid + ".verified.json"))
            seen = any(
                all(
                    covers(read(FD / "receipts" / (o["id"] + ".json"))["text"], q)
                    for q in fields
                )
                for o in r["ops"]
                if o["ok"] and o["name"] != "search"
            )
            if seen and g["correct"] is True:
                wins[a].append(c)
            elif (
                not seen
                and g["correct"] is False
                and g["field"] != "supported"
                and any(
                    p["case"] == c and p["arm"] == a and p["hit4"] == "True"
                    for p in pairs
                )
            ):
                by_arm[a].append(c)
    candidates = sorted(
        (key(c, a), c, a) for a, cs in by_arm.items() if wins[a] for c in cs
    )
    if not candidates:
        return {
            "open": False,
            "reason": "No paired eligible same-tool invocation failure and independent success",
        }
    _, case, a = candidates[0]
    return {
        "open": True,
        "arm": a,
        "cases": [case, min(wins[a], key=lambda c: key(c, a))],
    }


async def evaluate(action, rt):
    async def grades(jobs):
        async def one(rid):
            return await rt.grade(
                rid,
                lambda: asyncio.to_thread(grade, read(FD / "runs" / (rid + ".json"))),
            )

        return await ordered(jobs, one, rt.independent)

    if action == "gate":
        ids = [
            x["case"]
            for x in read(P / "new_queue.json")["cases"]
            if x["cohort"] == "core"
        ]
        assert (FD / "system/core-seal.json").exists()
        await grades(["core-" + c + "-O" for c in ids])

        async def one(c):
            return await rt.grade("gate-" + c, lambda: asyncio.to_thread(o_review, c))

        rows = await ordered(ids, one, rt.independent)
        return time_lock(
            FD / "system/reserve-gate.json",
            {"open": reserve_trigger(rows), "input_arms": ["O"], "rows": rows},
        )
    if action == "bundle":
        gate = pick_bundle()
        lock(FD / "system/bundle-gate.json", gate)
        if not gate["open"]:
            return
        jobs = [
            (ph, c, gate["arm"])
            for c in gate["cases"]
            for ph in ("bundle-base", "bundle-text")
        ]
        await ordered(
            jobs, lambda j: run(j[1], j[2], j[0], j[0] == "bundle-text"), rt.independent
        )
        return seal("bundle", jobs)
    ph = action.removeprefix("grade-")
    if ph == "bundle" and not read(FD / "system/bundle-gate.json")["open"]:
        return
    if ph == "reserve" and not read(FD / "system/reserve-gate.json")["open"]:
        return
    jobs = read(FD / "system" / (ph + "-seal.json"))["runs"]
    for rid, h in jobs.items():
        assert h == filehash(FD / "runs" / (rid + ".json"))
    return await grades(list(jobs))
