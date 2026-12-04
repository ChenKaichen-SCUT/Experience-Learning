"""Paired comparisons on independent questions, returning ties and unavailable cases explicitly."""

from collections import Counter, defaultdict
from datetime import datetime
from math import comb

from common import jsonl, table
from fd8_common import ARMS, FD, P, R, digest, norm, read, sha
from fd8_metrics import costs, length
from fd8_tools import covers


def observations(run):
    # Scoring's inherited block parser needs only the actual FD8 boundary and private receipt directory.
    import fd7_score
    from fd8_runner import boundary

    fd7_score.FD = FD
    fd7_score.begin = boundary
    return fd7_score.blocks(run)


def semantics(a, b):
    if a is None or b is None:
        return "unknown"
    if a == b:
        return "both_correct" if a else "both_wrong"
    return "rescued" if a else "regressed"


def exact_p(w, l):
    n = w + l
    return (
        min(1, 2 * sum(comb(n, i) for i in range(min(w, l) + 1)) / 2**n) if n else None
    )


def binomial_limits(k, n, alpha):
    """Invert the binomial CDF for a two-sided Clopper-Pearson interval."""

    def invert(count, probability):
        low, high = 0.0, 1.0
        for _ in range(55):
            p = (low + high) / 2
            cdf = sum(comb(n, j) * p**j * (1 - p) ** (n - j) for j in range(count + 1))
            if cdf > probability:
                low = p
            else:
                high = p
        return (low + high) / 2

    return (
        invert(k - 1, 1 - alpha / 2) if k else 0.0,
        invert(k, alpha / 2) if k < n else 1.0,
    )


def paired_interval(wins, losses, scorable):
    # Each discordant category is a binomial marginal over the same paired questions.
    # The two 97.5% marginal intervals cover jointly with probability at least 95%.
    if not scorable:
        return None
    low_w, high_w = binomial_limits(wins, scorable, 0.025)
    low_l, high_l = binomial_limits(losses, scorable, 0.025)
    return [low_w - high_l, high_w - low_l]


def redacted_result(r, g, stat, financial):
    search = sum(
        o["name"] == "search" and not r["phase"].startswith(("local", "bundle"))
        for o in r["ops"]
    )
    reader_name = {
        "H": "read_document",
        "G-B": "read_document",
        "G-D": "inspect_seen_document",
        "G-R": "read_document",
    }.get(r["arm"])
    reads = sum(reader_name is not None and o["name"] == reader_name for o in r["ops"])
    return {
        "run": r["run"],
        "case": r["case"],
        "arm": r["arm"],
        "phase": r["phase"],
        "started": True,
        "status": r["status"],
        "correct": g["correct"],
        "method": g["method"],
        "field": g["field"],
        "relations": g["relations"],
        "submitted_field_supported": g["correct"] is True and g["field"] == "supported",
        "trajectory_sha256": digest(r),
        "final_sha256": sha(r["final"].encode()),
        "operations": r["operations"],
        "searches": search,
        "reads": reads,
        "unregistered_operations": r["operations"] - reads - search,
        "successful_searches": sum(o["name"] == "search" and o["ok"] for o in r["ops"]),
        "decisions": r["turns"],
        "budget_terminal": r["status"] == "budget_final",
        "denied_after_budget": len(r["denials"]),
        "wall_seconds": r["seconds"],
        "api_requests": financial["requests"],
        "usage": financial["usage"],
        "usd_interval": financial["usd_interval"],
        **stat,
    }


def analyze(runs, records, stat):
    docs = read(FD / "reviewer/witnesses.json")
    bycase = defaultdict(dict)
    out = {}
    ev = {}
    local_e = []
    attr = []
    decs = []
    extra = read(FD / "system/bundle-gate.json")
    for r in runs:
        rid = r["run"]
        c = r["case"]
        a = r["arm"]
        phase = r["phase"]
        g = read(FD / "scoring" / (rid + ".verified.json"))
        assert g["trajectory_sha256"] == digest(r)
        billed = [
            x for x in records if x.get("run") == rid and x["kind"] != "gate_review"
        ]
        financial = costs(billed)
        row = redacted_result(r, g, stat[rid], financial)
        row["actor_only_usd_interval"] = costs(
            [x for x in billed if x["kind"] in ("actor", "terminal")]
        )["usd_interval"]
        row["grading_usd_interval"] = costs(
            [x for x in billed if x["kind"] in ("grade", "support")]
        )["usd_interval"]
        out[rid] = row
        ob = observations(r)
        wit = []
        for w in g["witnesses"]:
            o = next(x for x in ob if x["key"] == w["key"])
            lo, hi = w["within"]
            q = o["text"][lo:hi]
            assert sha(q.encode()) == w["quote_sha256"]
            ref = {
                "doc_sha256": w["doc_sha256"],
                "quote_sha256": w["quote_sha256"],
                "quote": q,
                "role": w["role"],
                "key": w["key"],
                "source_chars": w["source_chars"],
            }
            wit.append(ref)
        ev[rid] = (wit, ob)
        if phase in ("core", "reserve"):
            bycase[c][a] = row
        else:
            primary = docs[c][0]
            spans = [v for v in primary["spans"] if v["role"] == "field"]
            found = []
            selected = []
            seen_signals = []
            for op in r["ops"]:
                rec = read(FD / "receipts" / (op["id"] + ".json"))
                if (
                    op["name"] in ("read_document", "inspect_seen_document")
                    and rec["request"]["args"].get("docid") == primary["doc"]
                ):
                    selected.append(op["id"])
                if any(covers(rec["text"], sp["text"]) for sp in spans):
                    found.append(op["id"])
                if (
                    "[truncated" in rec["text"].lower()
                    or "no line of document" in rec["text"].lower()
                ):
                    seen_signals.append(op["id"])
            loc = {
                "case": c,
                "arm": a,
                "run": rid,
                "phase": phase,
                "frozen_kind": primary["kind"],
                "target_doc_sha256": primary["doc_sha256"],
                "field_spans": [v["sha256"] for v in spans],
                "target_selected": selected,
                "field_exposed_by_ops": found,
                "field_in_prefix": any(s["prefix"] for s in spans)
                or primary["equivalent_other_window"],
                "visible_truncation_or_no_match": seen_signals,
                "field_independent_review": g["field"],
                "relations": g["relations"],
                "correct": g["correct"],
                "actor_decisions": [d["id"] for d in r["decisions"]],
                "observation_witnesses": [
                    {k: v for k, v in z.items() if k != "quote"} for z in wit
                ],
            }
            local_e.append(loc)
            kinds = []
            if g["correct"] is None:
                kinds.append("technical_unknown")
            if primary["kind"] in ("not_in_selected_docs", "partial_only"):
                kinds.append("unconfirmed_source_or_incomplete_chain")
            if primary["kind"] == "visible_required" and g["correct"]:
                kinds.append("success_field_already_visible")
            if primary["kind"] == "hidden_required":
                if found and g["correct"]:
                    kinds.append("field_acquired_correct")
                elif found and g["correct"] is False:
                    kinds.append("evidence_use")
                elif not found and g["correct"] and g["field"] == "supported":
                    kinds.append("supported_alternate_evidence")
                elif not selected:
                    kinds.append("target_document_not_selected")
                else:
                    if a == "G-B" and c == "F03":
                        kinds.append("verified_extraction_ceiling_on_selected_book")
                    else:
                        kinds.append("selected_document_no_certified_span")
                    if seen_signals:
                        kinds.append("observed_feedback_without_field_recovery")
            if not kinds:
                kinds.append("unknown_or_other_source")
            attr.append(
                {
                    "case": c,
                    "arm": a,
                    "phase": phase,
                    "run": rid,
                    "layers": kinds,
                    "pending_or_missing_is_unknown": True,
                    "operations": [
                        {"id": o["id"], "visible_sha256": o["visible_sha256"]}
                        for o in r["ops"]
                    ],
                    "reviewed_witnesses": [z["quote_sha256"] for z in wit],
                }
            )
            for d in r["decisions"]:
                decs.append({"case": c, "arm": a, "run": rid, "phase": phase, **d})
    vis = []
    new_e = []
    strict = set()
    candidate_rescues = {}
    reviewfile = FD / "reviewer/reading-rescue-adjudication.json"
    adjudications = read(reviewfile) if reviewfile.exists() else {}
    for c, aa in bycase.items():
        o = aa["O"]
        allw = {}
        for a, r in aa.items():
            for w in ev[r["run"]][0]:
                if w["role"] == "field":
                    allw[(w["doc_sha256"], w["quote_sha256"])] = w
        for a, r in aa.items():
            rid = r["run"]
            own, obs = ev[rid]
            first_reads = []
            for (dh, qh), w in allw.items():
                first = None
                any_source = None
                for b in obs:
                    if norm(w["quote"]) not in norm(b["text"]):
                        continue
                    if any_source is None:
                        any_source = b["key"]
                    if dh in {
                        digest(str(i))
                        for i in [b.get("doc"), *b["accesses"]]
                        if i is not None
                    }:
                        first = b
                        break
                source_in_search = any(
                    b["kind"] == "search" and digest(str(b["doc"])) == dh for b in obs
                )
                item = {
                    "case": c,
                    "arm": a,
                    "run": rid,
                    "doc_sha256": dh,
                    "field_quote_sha256": qh,
                    "source_in_search": source_in_search,
                    "first_same_source_key": first["key"] if first else None,
                    "first_kind": first["kind"] if first else None,
                    "first_any_source_key": any_source,
                }
                vis.append(item)
                if (
                    first
                    and first["kind"] != "search"
                    and any(
                        ownw["quote_sha256"] == qh and ownw["role"] == "field"
                        for ownw in own
                    )
                ):
                    first_reads.append(item)
            observed_o = ev[o["run"]][1]
            gatepath = FD / "system/reserve-gate.json"
            og = (
                next((s for s in read(gatepath)["rows"] if s["case"] == c), {})
                if gatepath.exists()
                else {}
            )
            same_source = [
                v
                for v in first_reads
                if any(
                    digest(str(ob.get("doc"))) == v["doc_sha256"]
                    for ob in observed_o
                    if ob["kind"] == "search"
                )
            ]
            # All same-source candidates get an independent review of the prior windows.
            # A provisional O evidence label alone neither establishes nor excludes rescue.
            if r["correct"] is True and o["correct"] is False and same_source:
                candidate_rescues[rid] = {
                    "case": c,
                    "arm": a,
                    "O_run": o["run"],
                    "read_witnesses": same_source,
                    "O_evidence": o["field"],
                    "O_gate_visibility": og.get("status"),
                }
                decision = adjudications.get(rid, {})
                if (
                    decision.get("same_source_missing_before_read") is True
                    and decision.get("O_missing_equivalent_evidence") is True
                    and r["field"] == "supported"
                ):
                    strict.add(rid)
            new_e.append(
                {
                    "case": c,
                    "arm": a,
                    "run": rid,
                    "field": r["field"],
                    "relations": r["relations"],
                    "correct": r["correct"],
                    "first_read_field_same_source": first_reads,
                    "already_found_by_O": bool(same_source),
                    "strict_reading_rescue": rid in strict,
                    "witnesses": [
                        {k: v for k, v in z.items() if k != "quote"} for z in own
                    ],
                    "exact_source_wording_in_answer": any(
                        norm(z["quote"])
                        in norm(next(x["final"] for x in runs if x["run"] == rid))
                        for z in own
                        if z["role"] == "field"
                    ),
                }
            )
    from fd8_common import lock

    lock(FD / "reviewer/reading-rescue-candidates.json", candidate_rescues)
    if set(candidate_rescues) != set(adjudications):
        raise RuntimeError(
            "Independent before-read and O-window review needed for "
            + " ".join(sorted(set(candidate_rescues) - set(adjudications)))
        )
    jsonl(
        R / "reading_rescue_review.jsonl",
        [
            {
                **v,
                "run": rid,
                "independent_field_verdict": out[rid]["field"],
                "details": adjudications[rid],
                "confirmed": rid in strict,
            }
            for rid, v in candidate_rescues.items()
        ],
    )
    planned = read(P / "new_queue.json")["cases"]
    newrows = []
    pairs = []
    summaries = {}
    for x in planned:
        for a in x["order"]:
            newrows.append(
                bycase[x["case"]].get(a)
                or {
                    "case": x["case"],
                    "arm": a,
                    "phase": x["cohort"],
                    "planned_conditional": True,
                    "started": False,
                    "status": "reserve_not_triggered",
                    "correct": None,
                }
            )
    for a in ARMS:
        v = [r for r in newrows if r["arm"] == a and r["started"]]
        cnt = Counter(r["correct"] for r in v)
        n = len(v)
        billed = [
            x
            for x in records
            if x.get("arm") == a
            and (x.get("run") or "").startswith(("core-", "reserve-"))
            and x["kind"] != "gate_review"
        ]
        financial = costs(billed)
        branch_windows = [
            (
                datetime.fromisoformat(r["start_utc"]).timestamp(),
                datetime.fromisoformat(r["end_utc"]).timestamp(),
            )
            for r in runs
            if r["phase"] in ("core", "reserve") and r["arm"] == a
        ]
        summaries[a] = {
            "actor_only_usd_interval": costs(
                [x for x in billed if x["kind"] in ("actor", "terminal")]
            )["usd_interval"],
            "grading_usd_interval": costs(
                [x for x in billed if x["kind"] in ("grade", "support")]
            )["usd_interval"],
            "core_planned": 8,
            "reserve_planned_if_open": 4,
            "started": n,
            "scorable": n - cnt[None],
            "correct": cnt[True],
            "incorrect": cnt[False],
            "unknown": cnt[None],
            "accuracy_on_scorable": cnt[True] / (n - cnt[None])
            if n > cnt[None]
            else None,
            "accuracy_bounds": [cnt[True] / n, (cnt[True] + cnt[None]) / n]
            if n
            else None,
            "supported_correct": sum(r["submitted_field_supported"] for r in v),
            "complete_correct": sum(
                r["correct"] is True and r["relations"] == "complete" for r in v
            ),
            "strict_read_rescues": sum(r["run"] in strict for r in v),
            "first_read_supplied_field": sum(
                bool(z["first_read_field_same_source"]) for z in new_e if z["arm"] == a
            ),
            "first_read_supplied_supported_field": sum(
                bool(z["first_read_field_same_source"]) and z["field"] == "supported"
                for z in new_e
                if z["arm"] == a
            ),
            "searches": sum(r["searches"] for r in v),
            "reads": sum(r["reads"] for r in v),
            "operations": sum(r["operations"] for r in v),
            "unregistered_operations": sum(r["unregistered_operations"] for r in v),
            "denied_after_budget": sum(r["denied_after_budget"] for r in v),
            "read_payload_qwen_tokens": sum(r["read_payload_tokens"] for r in v),
            "search_payload_qwen_tokens": sum(r["search_payload_tokens"] for r in v),
            "cumulative_tool_context_qwen_tokens": sum(
                r["cumulative_tool_context_qwen_tokens"] for r in v
            ),
            "tool_errors": sum(r["semantic_tool_errors"] for r in v),
            "budget_finals": sum(r["budget_terminal"] for r in v),
            "summed_branch_s": round(sum(r["wall_seconds"] for r in v), 3),
            "active_branch_wall_union_s": round(length(branch_windows), 3),
            "cost_usd_per_started": [p / n for p in financial["usd_interval"]]
            if n
            else None,
            **financial,
        }
    allpairs = {}
    for a, b in [
        ("G-B", "G-D"),
        ("G-B", "G-R"),
        ("G-D", "G-R"),
        *((x, "H") for x in ARMS[2:]),
        *((x, "O") for x in ARMS[1:]),
    ]:
        pp = []
        for c, aa in bycase.items():
            v, z = aa[a], aa[b]
            effect = semantics(v["correct"], z["correct"])
            p = {
                "case": c,
                "left": a,
                "right": b,
                "outcome": effect,
                "strict_reading_rescue_over_O": b == "O" and v["run"] in strict,
                "left_field_supported": v["field"],
                "right_field_supported": z["field"],
                "ops_difference": v["operations"] - z["operations"]
                if effect != "unknown"
                else None,
                "paired_cost_usd_interval": [
                    v["usd_interval"][0] - z["usd_interval"][1],
                    v["usd_interval"][1] - z["usd_interval"][0],
                ]
                if effect != "unknown"
                else None,
            }
            pp.append(p)
            pairs.append(p)
        co = Counter(p["outcome"] for p in pp)
        scorable = len(pp) - co["unknown"]
        allpairs[a + "/" + b] = {
            k: co[k]
            for k in ("rescued", "regressed", "both_correct", "both_wrong", "unknown")
        } | {
            "net": co["rescued"] - co["regressed"],
            "scorable_pairs": scorable,
            "paired_difference": (co["rescued"] - co["regressed"]) / scorable
            if scorable
            else None,
            "paired_difference_conservative_95": paired_interval(
                co["rescued"], co["regressed"], scorable
            ),
            "exact_p_descriptive": exact_p(co["rescued"], co["regressed"]),
        }
    jsonl(R / "local_pairs.jsonl", [v for k, v in out.items() if v["phase"] == "local"])
    jsonl(R / "local_evidence.jsonl", local_e)
    jsonl(R / "local_decisions.redacted.jsonl", decs)
    jsonl(R / "failure_attribution.jsonl", attr)
    jsonl(
        R / "bundle_sensitivity.jsonl",
        [extra, *[v for v in out.values() if v["phase"].startswith("bundle")]],
    )
    jsonl(R / "new_task_results.jsonl", newrows)
    jsonl(R / "new_task_evidence.jsonl", new_e)
    jsonl(R / "new_pairs.jsonl", pairs)
    jsonl(R / "new_cross_arm_visibility.jsonl", vis)
    fields = [
        "run",
        "case",
        "arm",
        "phase",
        "operations",
        "searches",
        "successful_searches",
        "reads",
        "unregistered_operations",
        "semantic_tool_errors",
        "denied_after_budget",
        "read_payload_tokens",
        "search_payload_tokens",
        "cumulative_tool_context_qwen_tokens",
    ]
    table(
        R / "tool_usage.csv", fields, [{k: v[k] for k in fields} for v in out.values()]
    )
    return {
        "groups": summaries,
        "paired": allpairs,
        "activated_questions": len(bycase),
        "scheduled_core": 8,
        "preplanned_reserve": 4,
        "reserve_open": read(FD / "system/reserve-gate.json")["open"],
        "local_trajectories": sum(v["phase"] == "local" for v in out.values()),
        "bundle_trajectories": sum(
            v["phase"].startswith("bundle") for v in out.values()
        ),
        "primary_first_attempts": sum(v["started"] for v in newrows),
    }
