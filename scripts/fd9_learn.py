"""Two independent, evidence-grounded reviews, followed by the upstream staged edit ledger."""

import asyncio
import json
import re
from dataclasses import asdict
from functools import lru_cache

from experiment_runtime.scheduler import ordered
from fd9_common import (
    FD,
    MANUAL,
    ROOT,
    A,
    P,
    digest,
    filehash,
    gold,
    lock,
    manifest,
    norm,
    publish_bytes,
    question,
    read,
    sha,
    source_seal,
    time_lock,
    upstream,
)


def grades_by_case(phase):
    out = []
    for m in manifest()["cases"]:
        if m["cohort"] != phase:
            continue
        c = m["case"]
        runs = [read(FD / "runs" / (c + "-" + s + ".json")) for s in m["order"]]
        gs = [read(FD / "scoring" / (r["run"] + ".verified.json")) for r in runs]
        from fd9_score import choose

        best, fail = choose(runs, gs)
        k = sum(g["correct"] is True for g in gs)
        wrong = sum(g["correct"] is False for g in gs)
        out.append(
            {
                "case": c,
                "cohort": phase,
                "correct": k,
                "wrong": wrong,
                "unknown": 3 - k - wrong,
                "supported_correct": sum(
                    g["correct"] is True and g["field"] == "supported" for g in gs
                ),
                "class": "all_correct"
                if k == 3
                else "all_wrong"
                if wrong == 3
                else "mixed"
                if k and wrong
                else "unknown_or_insufficient",
                "reference": best["run"] if best else None,
                "failures": [r["run"] for r in fail],
                "scores": {g["run"]: digest(g) for g in gs},
            }
        )
    return out


def seal_sources():
    from fd9_common import require_seal

    require_seal("source-core")
    rows = grades_by_case("source-core")
    gate = read(P / "source_reserve_gate.json")
    if gate["open"]:
        require_seal("source-reserve")
        rows += grades_by_case("source-reserve")
    pairs = [
        {
            "id": r["case"] + "-" + f.split("-")[-1],
            "case": r["case"],
            "success": r["reference"],
            "failure": f,
        }
        for r in rows
        for f in r["failures"]
    ]
    lock(FD / "learning/pairs.json", pairs)
    return time_lock(
        P / "source_seal.json",
        {
            "rows": rows,
            "pairs": pairs,
            "trajectory_seals": {
                s: filehash(FD / "system" / (s + "-seal.json"))
                for s in ("source-core", "source-reserve")
                if (FD / "system" / (s + "-seal.json")).exists()
            },
            "selection_rule": "field-supported correct, complete relations first, least operations then decisions then rep, versus every scorable incorrect of that question",
        },
    )


def trace(r):
    from fd6_runner import BUDGET

    events = []
    for d in r["decisions"]:
        m = None
        for suff in ("", "-technical"):
            p = FD / "http" / (d["id"] + suff + ".response.json")
            if p.exists() and digest(data := read(p)) == d["response"]:
                m = data["choices"][0]["message"]
                break
        if m is None:
            raise ValueError("Missing authentic actor response")
        calls = m.get("tool_calls") or []
        events.append(
            {
                "id": d["id"],
                "turn": d["turn"],
                "kind": "assistant",
                "content": m.get("content") or "",
                "calls": [
                    {
                        "id": x["id"],
                        "name": x["function"]["name"],
                        "arguments": json.loads(x["function"]["arguments"]),
                    }
                    for x in calls
                ],
            }
        )
        for o in (o for o in r["ops"] if o["turn"] == d["turn"]):
            rec = read(FD / "receipts" / (o["id"] + ".json"))
            assert sha(rec["text"].encode()) == o["visible_sha256"]
            try:
                visible = json.loads(rec["text"])
            except ValueError:
                visible = rec["text"]
            events.append(
                {
                    "id": o["id"],
                    "kind": "tool",
                    "turn": d["turn"],
                    "call_id": rec["request"]["call_id"],
                    "name": o["name"],
                    "arguments": rec["request"]["args"],
                    "response": visible,
                }
            )
        denied = {v["call"] for v in r["denials"] if v["turn"] == d["turn"]}
        for i, x in enumerate(calls):
            if digest(x["id"]) in denied:
                events.append(
                    {
                        "id": d["id"] + "-denial-" + str(i),
                        "kind": "denial",
                        "turn": d["turn"],
                        "call_id": x["id"],
                        "response": BUDGET,
                    }
                )
    return {
        "events": events,
        "ordinary_final": r["final"],
        "status": r["status"],
        "operations": r["operations"],
        "score": read(FD / "scoring" / (r["run"] + ".verified.json")),
    }


def bundle(pair):
    from fd9_actor import menu

    c = pair["case"]
    assert c.startswith("S") and pair in source_seal()["pairs"]
    return {
        "question": question(c),
        "training_grading_reference": gold(c),
        "fixed_stages": (A / "K.md").read_text(encoding="utf8"),
        "tools": menu(),
        **{
            side: trace(read(FD / "runs" / (pair[k] + ".json")))
            for side, k in (("correct", "success"), ("incorrect", "failure"))
        },
    }


def check_quotes(entries, pair):
    found = []
    for side, k in (("correct", "success"), ("incorrect", "failure")):
        rr = read(FD / "runs" / (pair[k] + ".json"))
        lookup = {o["id"]: o for o in rr["ops"] if o["ok"]}
        for e in entries if isinstance(entries, list) else []:
            if not isinstance(e, dict):
                continue
            key = str(e.get("event", ""))
            quote = e.get("exact_quote")
            src = lookup.get(re.sub(r"-r\d+$", "", key))
            if not src or not isinstance(quote, str) or len(quote.strip()) < 4:
                continue
            rec = read(FD / "receipts" / (src["id"] + ".json"))
            items = (
                [(str(d["docid"]), d["snippet"]) for d in rec["docs"]]
                if src["name"] == "search"
                else [
                    (json.loads(rec["text"])["docid"], json.loads(rec["text"])["text"])
                ]
            )
            for doc, body in items:
                if norm(quote) in norm(body):
                    found.append(
                        {
                            "side": side,
                            "event": src["id"],
                            "doc_sha256": digest(doc),
                            "quote_sha256": sha(quote.encode()),
                            "observation_sha256": src["visible_sha256"],
                        }
                    )
                    break
    return found


def request(ident, kind, body, **meta):
    from fd7_control import TransportUnknown, call, payload
    from fd9_common import ledger_rows

    system = (P / "prompts" / (kind + ".txt")).read_text(encoding="utf8")
    req = payload(
        [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(body, ensure_ascii=False)},
        ],
        json_mode=True,
    )
    try:
        rsp = call(ident, kind, req, phase="learning-" + kind, **meta)
    except TransportUnknown:
        if any(r["status"] in ("reserved", "unsettled") for r in ledger_rows()):
            raise
        return {
            "status": "unknown",
            "technical": "no valid complete structured response",
        }, digest(req)
    return json.loads(rsp["choices"][0]["message"]["content"]), digest(req)


def review_one(pair, kind):
    path = FD / "learning" / (kind + "-" + pair["id"] + ".json")
    if path.exists():
        return read(path)
    body = bundle(pair)
    if kind == "reflect":
        prior = read(FD / "learning" / ("compare-" + pair["id"] + ".json"))
        body["previous_open_review"] = prior["raw"]
    result, inp = request(kind + "-" + pair["id"], kind, body, case=pair["case"])
    verified = check_quotes(result.get("evidence", []), pair)
    grounded = {w["side"] for w in verified} == {"correct", "incorrect"}
    required = ("condition", "action", "why", "do_not_apply_if", "falsifier")
    admit = (
        kind == "reflect"
        and result.get("status") == "ok"
        and grounded
        and result.get("stage") in ("FIND", "VERIFY", "DECIDE")
        and all(isinstance(result.get(k), str) and result[k].strip() for k in required)
    )
    return lock(
        path,
        {
            "id": kind + "-" + pair["id"],
            "case": pair["case"],
            "pair": pair,
            "input_sha256": inp,
            "raw": result,
            "verified_witnesses": verified,
            "grounded": grounded,
            "admit": bool(admit),
            "verification": "observed_only",
            "coverage": {
                "correct": len(body["correct"]["events"]),
                "incorrect": len(body["incorrect"]["events"]),
            },
            "reason": "admitted"
            if admit
            else "open_observation"
            if kind == "compare"
            else "no_confirmed_transferable_lesson",
        },
    )


async def review(kind, rt):
    if kind == "reflect":
        read(FD / "system/compare-seal.json")
    pairs = source_seal()["pairs"]

    async def one(p):
        return await asyncio.to_thread(review_one, p, kind)

    vals = await ordered(pairs, one, rt.sessions)
    return lock(
        FD / "system" / (kind + "-seal.json"), {v["id"]: digest(v) for v in vals}
    )


@lru_cache(maxsize=1)
def source_terms():
    targets = set()
    questions = set()
    docs = set()
    queries = set()
    for row in source_seal()["rows"]:
        c = row["case"]
        target = norm(gold(c))
        if target:
            targets.add(target)
        q = norm(question(c)).split()
        questions.update(" ".join(q[i : i + 7]) for i in range(len(q) - 6))
        for rep in ("r1", "r2", "r3"):
            run = read(FD / "runs" / (c + "-" + rep + ".json"))
            for op in run["ops"]:
                rec = read(FD / "receipts" / (op["id"] + ".json"))
                args = rec["request"]["args"]
                if args.get("docid"):
                    docs.add(str(args["docid"]).casefold())
                queries.add(norm(str(args.get("query", ""))))
    return targets, questions, docs, {q for q in queries if len(q) > 15}


def instance_risk(content):
    s = norm(content)
    if re.search(
        r"https?://|\b[SV]\d{2}-r\d|\b(?:1[5-9]|20)\d{2}\b", content, re.IGNORECASE
    ):
        return "instance_identifier"
    targets, questions, docs, queries = source_terms()
    for target in targets:
        if re.search(r"(?<!\w)" + re.escape(target) + r"(?!\w)", s):
            return "source_answer"
    for seq, reason in [
        (questions, "verbatim_question"),
        (queries, "exact_query"),
        (docs, "document_id"),
    ]:
        if any(x in s for x in seq):
            return reason
    return None


def curate():
    upstream()
    from search_ttl.curator.react_staged import _Conserv, _Ledger
    from search_ttl.experience.staged_playbook import StagedPlaybook

    conf = read(P / "config.redacted.json")["curator_yaml"]
    sealed = read(FD / "system/reflect-seal.json")
    refs = [read(FD / "learning" / (n + ".json")) for n in sorted(sealed)]
    assert all(digest(r) == sealed[r["id"]] for r in refs)
    refs = [r for r in refs if r["admit"]]
    book = StagedPlaybook.from_omegaconf(None)
    provenance = {}
    logs = []
    for i in range(0, len(refs), 5):
        step = i // 5 + 1
        batch = refs[i : i + 5]
        allowed = {r["id"] for r in batch}
        dest = FD / "checkpoints" / f"batch-{step:03}.json"
        ledger = _Ledger(
            book,
            _Conserv(**conf["conservativeness"]),
            step,
            char_budget=conf["char_budget"],
            reject_ratio=conf["reject_if_over_budget_ratio"],
            max_bullets_per_section=conf["max_bullets_per_section"],
        )
        before = sha(book.render().encode())
        brief = [
            {k: r[k] for k in ("id", "verified_witnesses")}
            | {
                k: r["raw"].get(k)
                for k in (
                    "stage",
                    "condition",
                    "action",
                    "why",
                    "do_not_apply_if",
                    "falsifier",
                    "alternative_explanations",
                )
            }
            for r in batch
        ]
        response, inp = request(
            f"curate-b{step:03d}",
            "curate",
            {
                "playbook": book.render(),
                "remaining_budget": ledger.remaining(),
                "grounded_reflections": brief,
            },
            step=step,
        )
        lock(
            FD / "learning" / f"curate-{step:03}.json",
            {"raw": response, "input_sha256": inp},
        )
        edits = response.get("edits", [])
        decisions = []
        for j, e in enumerate(edits if isinstance(edits, list) else []):
            if not isinstance(e, dict):
                continue
            src = e.get("sources")
            op = e.get("op")
            bid = e.get("id", "")
            stage = e.get("stage")
            content = e.get("content", "")
            problem = None
            if (
                not isinstance(src, list)
                or not src
                or not all(isinstance(i, str) and i in allowed for i in src)
            ):
                problem = "missing_batch_source"
            elif op not in ("ADD", "MODIFY", "DELETE"):
                problem = "invalid_operation"
            elif op != "DELETE" and (
                not isinstance(content, str)
                or not content.strip()
                or re.search(r"(?m)^\s*(?:#|\[[FVD]-\d+\])", content)
            ):
                problem = "invalid_content"
            elif op != "DELETE":
                problem = instance_risk(content)
            if not problem:
                n = len(ledger.ops)
                if op == "ADD" and stage in ("FIND", "VERIFY", "DECIDE"):
                    out = ledger.add(stage, content, src)
                elif op == "MODIFY":
                    out = ledger.modify(bid, content, src)
                elif op == "DELETE":
                    out = ledger.delete(bid, str(e.get("reason", "")), src)
                else:
                    out = "invalid stage"
                if len(ledger.ops) == n:
                    problem = out
                else:
                    v = ledger.ops[-1]
                    key = v.bullet_id_after or v.bullet_id_before
                    if op == "DELETE":
                        provenance.pop(key, None)
                    elif op == "ADD":
                        provenance[key] = sorted(set(src))
                    else:
                        provenance[key] = sorted(
                            set(provenance.get(key, [])) | set(src)
                        )
            decisions.append(
                {
                    "index": j,
                    "op": op,
                    "applied": not problem,
                    "reason": problem or "validated_by_upstream_ledger",
                    "sources": src if isinstance(src, list) else [],
                    "proposal_sha256": digest(e),
                }
            )
        book = ledger.experience
        obj = {
            "step": step,
            "before_sha256": before,
            "after_sha256": sha(book.render().encode()),
            "text": book.render(),
            "provenance": dict(provenance),
            "decisions": decisions,
            "native_ops": [asdict(op) for op in ledger.ops],
            "reflection_ids": sorted(allowed),
        }
        lock(dest, obj)
        logs.append(digest(obj))
    end = {
        "text": book.render(),
        "provenance": provenance,
        "batch_hashes": logs,
        "eligible": len(refs),
    }
    return lock(FD / "learning/curated.json", end)


def freeze_assets():
    upstream()
    from fd4_tools import reader
    from search_ttl.agent.prompts import render_system_prompt
    from search_ttl.experience.staged_playbook import STAGES, StagedPlaybook

    result = read(FD / "learning/curated.json")
    text = result["text"]
    assert all(v in text for s in STAGES.values() for v in s["desc"])
    book = StagedPlaybook.from_text(text)
    entries = [b for s in book.list_sections() for b in book.read_section(s.name)]
    assert {b.bullet_id for b in entries} == set(result["provenance"])
    for b in entries:
        assert not instance_risk(b.content)
    publish_bytes(A / "L.md", text.encode())
    tok = reader()[1]
    assets = {}
    for a, v in [
        ("N", None),
        ("K", (A / "K.md").read_text(encoding="utf8")),
        ("F", MANUAL.read_text(encoding="utf8")),
        ("L", text),
    ]:
        assets[a] = {
            "chars": len(v or ""),
            "bytes": len((v or "").encode()),
            "tokens": len(tok.encode(v or "", add_special_tokens=False)),
            "system_sha256": sha(render_system_prompt(v).encode()),
            "stages": {
                s.name: s.bullet_count
                for s in StagedPlaybook.from_text(v).list_sections()
            }
            if v
            else {},
        }
    return time_lock(
        P / "asset_freeze.json",
        {
            "source_seal_sha256": filehash(P / "source_seal.json"),
            "learned_sha256": filehash(A / "L.md"),
            "asset_files": {
                p.relative_to(ROOT).as_posix(): filehash(p)
                for p in (A / "K.md", A / "L.md")
            },
            "curator_checkpoints": result["batch_hashes"],
            "arms": assets,
            "identical_K_L": assets["K"]["system_sha256"]
            == assets["L"]["system_sha256"],
            "final_valid_checkpoint": True,
        },
    )
