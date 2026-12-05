"""Compute predeclared paired effects and locally review all main discordances and fixed controls."""

from collections import Counter

from fd9_qwen_common import ARMS, WORK, digest, dump, read, sha, slots
from fd9_qwen_learn import message, structured
from fd9_qwen_model import Capacity, LocalFault, records
from fd9_qwen_protocol import COMPARISONS
from fd9_qwen_schemas import arr, obj, S


def all_rows():
    from fd9_common import filehash

    calls = {r["id"]: r for r in records()}
    rows = []
    for s in slots():
        i = f"qwen-{s['case']}-{s['arm']}"
        p = WORK / "runs" / (i + ".json")
        gfile = WORK / "scoring" / (i + ".verified.json")
        prev = [
            r for k, r in calls.items() if k.startswith(i + "-d") or k == i + "-close"
        ]
        z = {
            **s,
            "run": i,
            "started": bool(prev or p.exists()),
            "sealed": p.exists(),
            "graded": gfile.exists(),
            "correct": None,
            "field": None,
            "relations": None,
            "status": "in_progress" if prev else "not_started",
            "actor_input_tokens": sum(
                v.get("usage", {}).get("prompt_tokens", 0) for v in prev
            ),
            "actor_output_tokens": sum(
                v.get("usage", {}).get("completion_tokens", 0) for v in prev
            ),
            "actor_seconds_sum": sum(v.get("seconds", 0) for v in prev),
            "remote_api_cost": 0,
        }
        if p.exists():
            r = read(p)
            decisions = r["decisions"]
            ops = r["ops"]
            proj = [
                (d["turn"], read(WORK / "checkpoints" / (d["id"] + ".context.json")))
                for d in decisions
            ]
            z.update(
                status=r["status"],
                fault=r["fault"],
                seconds=r["seconds"],
                start_utc=r["start_utc"],
                end_utc=r["end_utc"],
                turns=r["turns"],
                operations=r["operations"],
                search=sum(o["name"] == "search" for o in ops),
                read=sum(o["name"] == "read_document" for o in ops),
                tool_errors=sum(not o["ok"] for o in ops),
                denied=len(r["denials"]),
                projection_requests=sum(v["applied"] for _, v in proj),
                first_projection=next((t for t, v in proj if v["applied"]), None),
                removed_tokens_summed_per_request=sum(
                    v["original_tokens"] - v["actual_tokens"] for _, v in proj
                ),
                projected_event_ids=sorted(
                    {c["call"] for t, v in proj for c in v["changes"]}
                ),
                final_answer_sha256=sha(r["final"].encode()),
                run_sha256=filehash(p),
                first_action_sha256=ops[0]["args_sha256"] if ops else None,
                ordinary_terminal=bool(r["final"].strip()),
                visible_sequence_sha256=digest(
                    [
                        [o["turn"], o["name"], o["args_sha256"], o["visible_sha256"]]
                        for o in ops
                    ]
                ),
            )
        if gfile.exists():
            g = read(gfile)
            z.update(
                correct=g["correct"],
                field=g["field"],
                relations=g["relations"],
                method=g["method"],
                explicit_abstention=g["explicit_abstention"],
                witnesses=[
                    {k: v for k, v in w.items() if k != "quote"} for w in g["witnesses"]
                ],
                grade_sha256=filehash(gfile),
                support_chunk_count=len(g["chunks"]),
                grading_fault=g.get("fault"),
            )
        rows.append(z)
    return rows


def pairing(rows):
    from fd8_compare import exact_p, paired_interval
    from fd9_results import boot, describe

    by = {(r["case"], r["arm"]): r for r in rows}
    cases = sorted({r["case"] for r in rows})

    def part(a, b, metric):
        x, y = a[metric], b[metric]
        if metric == "field":
            x, y = [
                None if v in (None, "uncertain") else v == "supported" for v in (x, y)
            ]
        if metric == "relations":
            x, y = [
                None if v in (None, "uncertain") else v == "complete" for v in (x, y)
            ]
        if x is None or y is None:
            return "unknown"
        if x == y:
            return "both_correct" if x else "both_wrong"
        return "rescued" if x else "regressed"

    groups = {}
    for a in ARMS:
        subset = [r for r in rows if r["arm"] == a]
        corr = sum(r["correct"] is True for r in subset)
        wrong = sum(r["correct"] is False for r in subset)
        groups[a] = {
            "planned": len(subset),
            "started": sum(r["started"] for r in subset),
            "sealed": sum(r["sealed"] for r in subset),
            "graded": sum(r["graded"] for r in subset),
            "correct": corr,
            "wrong": wrong,
            "unknown_among_graded": sum(
                r["graded"] and r["correct"] is None for r in subset
            ),
            "unscored_or_unrun": sum(not r["graded"] for r in subset),
            "correct_rate_bounds": [corr / len(subset), 1 - wrong / len(subset)],
            "field_supported": sum(r["field"] == "supported" for r in subset),
            "full_relations": sum(r["relations"] == "complete" for r in subset),
            "supported_correct": sum(
                r["field"] == "supported" and r["correct"] is True for r in subset
            ),
            "full_correct": sum(
                r["relations"] == "complete"
                and r["field"] == "supported"
                and r["correct"] is True
                for r in subset
            ),
            "full_trajectories_with_projection": sum(
                (r.get("projection_requests") or 0) > 0 for r in subset
            ),
            "terminal_types": dict(Counter(r["status"] for r in subset)),
            "resources": {
                k: describe([r[k] for r in subset if r["sealed"]])
                for k in (
                    "operations",
                    "turns",
                    "read",
                    "search",
                    "seconds",
                    "actor_input_tokens",
                    "actor_output_tokens",
                    "projection_requests",
                )
            },
        }
    comparisons = {}
    items = []
    for left, right in COMPARISONS:
        ckey = left + " minus " + right
        cur = []
        for c in cases:
            a, bb = by[c, left], by[c, right]
            v = {
                "case": c,
                "left": left,
                "right": right,
                **{k: part(a, bb, k) for k in ("correct", "field", "relations")},
            }
            if a["sealed"] and bb["sealed"]:
                for k in (
                    "operations",
                    "turns",
                    "read",
                    "search",
                    "seconds",
                    "actor_input_tokens",
                    "actor_output_tokens",
                ):
                    v["delta_" + k] = a[k] - bb[k]
            items.append(v)
            cur.append(v)
        comp = {}
        for metric in ("correct", "field", "relations"):
            n = len(cur)
            counts = Counter(z[metric] for z in cur)
            w, loss, u = counts["rescued"], counts["regressed"], counts["unknown"]
            s = n - u
            comp[metric] = {
                "counts": {
                    k: counts[k]
                    for k in (
                        "rescued",
                        "regressed",
                        "both_correct",
                        "both_wrong",
                        "unknown",
                    )
                },
                "scorable_pairs": s,
                "planned": n,
                "observed_delta": (w - loss) / s if s else None,
                "planned_bounds": [(w - loss - u) / n, (w - loss + u) / n],
                "conservative_paired95": paired_interval(w, loss, s),
                "mcnemar_exact": exact_p(w, loss),
                "paired_bootstrap95": boot(
                    [
                        1
                        if v[metric] == "rescued"
                        else -1
                        if v[metric] == "regressed"
                        else 0
                        for v in cur
                        if v[metric] != "unknown"
                    ]
                ),
            }
        comp["resources"] = {
            k: {"description": describe(x), "paired_bootstrap95": boot(x)}
            for k in (
                "operations",
                "turns",
                "seconds",
                "read",
                "search",
                "actor_input_tokens",
                "actor_output_tokens",
            )
            if (
                x := [
                    v["delta_" + k]
                    for v in cur
                    if v["correct"] != "unknown" and "delta_" + k in v
                ]
            )
        }
        comparisons[ckey] = comp
    return {
        "unit": "24 independent official validation questions; per-question comparisons",
        "groups": groups,
        "paired": comparisons,
        "bootstrap_seed": 906,
        "bootstrap_draws": 10000,
    }, items


CASE_SCHEMA = obj(
    {
        "differences": arr(
            obj(
                {
                    "events": arr(S),
                    "frozen_rule_ids": arr(S),
                    "description_zh": S,
                    "limitation_zh": S,
                }
            )
        ),
        "alternative_zh": S,
    }
)
CASE_PROMPT = """Analyze this paired benchmark evidence. Only the listed native tool actions, verified quoted observations and final-context visibility are evidence. A rule can apply without an outcome change. Explain differences and counterexamples in Chinese in short general terms. Cite actual event IDs and existing frozen bullet IDs if relevant. Do not include the answer, full questions, search strings, proper names, docids, dates or source-specific facts in the explanation. Distinguish retrieval, reading, comprehension, projection and genuine uncertainty as indicated by these traces. Do not assert rule causation. Omit a difference if it has no direct event."""


def dossier(b, z):
    a, c = z["left"], z["right"]
    case = z["case"]
    pair = f"{case}-{a}-{c}"
    result = WORK / "reviewer" / (pair + ".json")
    if result.exists():
        return read(result)
    branches = []
    valid = {}
    concrete = []
    for arm in (a, c):
        i = "qwen-" + case + "-" + arm
        r = read(WORK / "runs" / (i + ".json"))
        g = read(WORK / "scoring" / (i + ".verified.json"))
        steps = []
        for op in r["ops"]:
            rec = read(WORK / "receipts" / (op["id"] + ".json"))
            d = {
                "event": op["id"],
                "turn": op["turn"],
                "step": op["step"],
                "tool": op["name"],
                "arguments": rec["request"]["args"],
                "ok": op["ok"],
                "visible_digest": op["visible_sha256"],
                "ranked_docs": [str(v["docid"]) for v in rec.get("docs", [])],
            }
            steps.append(d)
            valid[op["id"]] = op
        fields = [w for w in g["witnesses"] if w["role"] == "field"]
        first = min(fields, key=lambda w: w["step"]) if fields else None
        branches.append(
            {
                "arm": arm,
                "events": steps,
                "answer_correct": g["correct"],
                "ordinary_final": r["final"],
                "field": g["field"],
                "relations": g["relations"],
                "witnesses": g["witnesses"],
                "first_verified_field": first,
                "final_type": r["status"],
                "projection_turns": [
                    d["turn"] for d in r["decisions"] if d["projection"]
                ],
            }
        )
        concrete.append(
            {
                "arm": arm,
                "first_field": (
                    {k: v for k, v in first.items() if k != "quote"} if first else None
                ),
                "verified_projection_turns": branches[-1]["projection_turns"],
                "candidate_fields": [
                    {
                        "event": w["event"],
                        "doc_sha256": w["doc_sha256"],
                        "quote_sha256": w["quote_sha256"],
                        "seen_on_final": w["visible_on_final"],
                    }
                    for w in fields
                ],
                "ordinary_operations": [
                    {
                        "event": op["id"],
                        "step": op["step"],
                        "tool": op["name"],
                        "ok": op["ok"],
                        "arguments_sha256": op["args_sha256"],
                        "read_page": d["arguments"].get("page", 0)
                        if op["name"] == "read_document"
                        else None,
                    }
                    for op, d in zip(r["ops"], steps)
                ],
            }
        )
    for j, side in enumerate(branches):
        fields = [w for w in side["witnesses"] if w["role"] == "field"]
        other = branches[1 - j]
        history = {
            digest(d): op["step"]
            for op in reversed(other["events"])
            if op["tool"] == "search" and op["ok"]
            for d in op["ranked_docs"]
        }
        concrete[j]["first_other_retrieval_of_this_field_doc"] = min(
            (history[w["doc_sha256"]] for w in fields if w["doc_sha256"] in history),
            default=None,
        )
    book = read(WORK / "learning/curated.json")
    known = set(book["provenance"])
    packet = {
        "question": read(WORK / "cases" / (case + ".input.json"))["question"],
        "grading_reference": read(WORK / "scoring" / (case + ".gold.json"))["target"],
        "manual": book["text"],
        "branches": branches,
        "computed_cross_branch_opportunities": concrete,
        "outcome": z["correct"],
    }
    raw = None
    try:
        raw = structured(
            b,
            "paired_analysis",
            "qwen-review-" + pair,
            message(CASE_PROMPT, packet),
            CASE_SCHEMA,
            "analysis",
        )
    except (LocalFault, Capacity) as err:
        fault = str(err)
    else:
        fault = None
    verified = [
        d
        for d in (raw or {}).get("differences", [])
        if d["events"]
        and all(e in valid for e in d["events"])
        and all(k in known for k in d["frozen_rule_ids"])
    ]
    return dump(
        result,
        {
            "case": case,
            "left": a,
            "right": c,
            "outcome": z["correct"],
            "concrete": concrete,
            "local_model_evidence": verified,
            "raw": raw,
            "fault": fault,
        },
    )


def analyze(b):
    read(WORK / "system/validation-grades.json")
    rows = all_rows()
    summary, ps = pairing(rows)
    assert len(rows) == 96 and all(r["graded"] for r in rows)
    primary = [p for p in ps if p["left"] == "L-T" and p["right"] == "K"]
    eligible = [
        p
        for p in ps
        if p["left"] == "L-T"
        and p["right"] in ("K", "F")
        and p["correct"] in ("rescued", "regressed")
    ]
    for cat in ("both_correct", "both_wrong"):
        eligible.extend([p for p in primary if p["correct"] == cat][:4])
    output = {}
    for p in eligible:
        item = dossier(b, p)
        output["-".join([p["case"], p["left"], p["right"]])] = digest(item)
    dump(
        WORK / "reviewer/analysis-seal.json",
        {
            "cases": output,
            "paired_summary_sha256": digest(summary),
            "all_scored_rows": len(rows),
        },
    )
