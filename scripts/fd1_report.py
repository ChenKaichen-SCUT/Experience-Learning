"""Build redacted historical cases, matched pairs and opportunity-based counts from real windows."""

from collections import Counter, defaultdict

from common import canonical, dump, jsonl, read, sha, table
from fd1_data import decrypt
from fd1_review import blind_key, load_trace, prefix
from fd1_sources import MODELS, PLAN, PRIVATE, PUBLIC, scan_ids


def public_windows(call, aliases):
    return [
        {"rank": d["rank"], "document": aliases[d["docid"]], "window_sha256": d["window_sha256"]}
        for d in call["docs"]
    ]


def window_audit(run, gold, evidence, aliases):
    occurrences = defaultdict(list)
    for c in run["calls"]:
        for d in c["docs"]:
            occurrences[d["docid"]].append((c["position"], d["rank"], d["window_sha256"]))
    first = min(
        (
            (rows[0][0], rows[0][1], docid, rows[0][2])
            for docid, rows in occurrences.items()
            if docid in gold
        ),
        default=None,
    )
    anchor = None
    if first:
        n, rank, docid, h = first
        hits = [p for p, _, h2 in occurrences[docid] if h == h2]
        queries = [run["calls"][p - 1]["arguments"]["query"] for p in hits]
        anchor = {
            "step": n,
            "raw_event_index": run["calls"][n - 1]["index"],
            "rank": rank,
            "document": aliases[docid],
            "window_sha256": h,
            "appearances": len(hits),
            "distinct_queries": len(set(queries)),
            "further_distinct_queries": len(set(queries[1:]) - {queries[0]}),
        }
    return {
        "unique_documents": len(occurrences),
        "distinct_windows": len({v[2] for L in occurrences.values() for v in L}),
        "max_distinct_windows_per_document": max(
            (len({v[2] for v in rows}) for rows in occurrences.values()), default=0
        ),
        "gold_documents_total": len(gold),
        "gold_documents_seen": len(occurrences.keys() & gold),
        "evidence_documents_total": len(evidence),
        "evidence_documents_seen": len(occurrences.keys() & evidence),
        "first_gold": anchor,
    }


def event(run, call, aliases, stage, rank, before, action, after, quality, blind_note=None):
    n = call["position"]
    return {
        "case": run["case"],
        "model": run["model"],
        "source_kind": "BCP_EXTERNAL",
        "search_number": n,
        "original_event_index": call["index"],
        "event_id": f"{run['case']}-{run['model']}-s{n:02}",
        "purpose": stage,
        "tool": call["name"],
        "original_arguments_sha256": sha(call["arguments_raw"].encode()),
        "before_prefix_sha256": sha(canonical(prefix(run, n - 1))),
        "after_prefix_sha256": sha(canonical(prefix(run, n))),
        "visible_state_before": before,
        "move": action,
        "reviewed_rank": rank,
        "observed_feedback": after,
        "evidence_after": quality,
        "windows": public_windows(call, aliases),
        "first_pass_note": blind_note,
        "remaining_budget": None,
        "visibility": "original recorded return only",
    }


def cases_and_events():
    cases = []
    events = []
    selected = read(PRIVATE / "chosen.json")
    qa = read(PRIVATE / "projected_encrypted.json")
    notes = read(PLAN / "case_review.json")
    foci = read(PLAN / "focal_events.json")["runs"]
    first_pass = read(PLAN / "first_pass.json")["after_first_search"]
    keys = {v: k for k, v in blind_key().items()}
    selection = read(PLAN / "selection.lock.json")
    if selection["scan_hash"] != sha(canonical(scan_ids())) or selection[
        "chosen_order_hash"
    ] != sha(canonical([c["qid"] for c in selected])):
        raise ValueError("Frozen sample differs")
    for case in selected:
        q = case["qid"]
        cid = case["case"]
        gold = {decrypt(d["docid"]) for d in qa[q]["gold_docs"] or []}
        evidence = {decrypt(d["docid"]) for d in qa[q]["evidence_docs"] or []}
        traces = {m: load_trace(cid + "-" + m) for m in MODELS}
        docids = {d["docid"] for r in traces.values() for c in r["calls"] for d in c["docs"]}
        aliases = {
            d: f"W{i:03}"
            for i, d in enumerate(sorted(docids, key=lambda d: sha((q + "|" + d).encode())), 1)
        }
        for m, r in traces.items():
            stem = cid + "-" + m
            score = case["scores"][m]
            note = dict(zip(notes["fields"], notes["runs"][stem], strict=True))
            review = window_audit(r, gold, evidence, aliases)
            b = keys[stem]
            if selection["early_prefixes"][b]["sha256"] != sha(canonical(prefix(r, 1))):
                raise ValueError("Blind prefix mismatch")
            if r["reported_search_count"] != len(r["calls"]):
                raise ValueError("Source search count mismatch")
            n = note["first_linked_reference_person_search_if_eligible"]
            if n is not None and (not review["first_gold"] or n != review["first_gold"]["step"]):
                raise ValueError("Named-person window annotation differs from source locator")
            cases.append(
                {
                    "case": cid,
                    "stratum": case["stratum"],
                    "source_kind": "BCP_EXTERNAL",
                    "model": m,
                    "source_row_one_based": score["line"],
                    "encrypted_row_sha256": score["line_sha256"],
                    "outcome": score["outcome"],
                    "grading_basis": score["basis"],
                    "grading_origin": "local isolated terminal vs official reference",
                    "confidence": "normalized_exact"
                    if score["basis"] == "normalized_exact"
                    else "decidable_local_review",
                    "status": r["status"],
                    "final_event_index": score["final_event"],
                    "searches": len(r["calls"]),
                    "event_count": len(r["events"]),
                    "n_tool_return_missing": sum(c["visible"] is None for c in r["calls"]),
                    "window_audit": review,
                    **note,
                }
            )
            first = r["calls"][0]
            entry = event(
                r,
                first,
                aliases,
                "first_search",
                None,
                "只有题面，尚无历史工具返回。",
                "首次搜索的查询与回包概括见首遍记录。",
                first_pass[b],
                "first_pass_only",
                first_pass[b],
            )
            events.append(entry)
            for step, rank, stage, before, move, after, quality in foci[stem]:
                events.append(
                    event(
                        r, r["calls"][step - 1], aliases, stage, rank, before, move, after, quality
                    )
                )
    return cases, events


def pairs(cases, events):
    by_event = {(e["case"], e["model"], e["search_number"]): e for e in events}

    def unpack(cid, spec):
        if spec is None:
            return [], []
        moves = []
        feedback = []
        if isinstance(spec[0], str):
            spec = [spec]
        for m, n in spec:
            e = by_event[cid, m, n]
            moves.append(
                {
                    k: e[k]
                    for k in ("model", "event_id", "search_number", "original_event_index", "move")
                }
            )
            feedback.append(
                {
                    k: e[k]
                    for k in ("event_id", "reviewed_rank", "observed_feedback", "evidence_after")
                }
            )
        return moves, feedback

    result = []
    for cid, obj in read(PLAN / "pair_review.json").items():
        p = dict(obj)
        for side in ("fail", "success"):
            p[side + "_move"], p[side + "_feedback"] = unpack(cid, p[side + "_move"])
        result.append(
            {
                "case": cid,
                "stratum": next(c["stratum"] for c in cases if c["case"] == cid),
                "source_kind": "BCP_EXTERNAL",
                "same_question": True,
                "same_model_configuration": False,
                "configuration_limits": "Same published retriever family and observed five hits. GPT-5 vs o3; per-run prompts, limits and model snapshots unknown.",
                **p,
            }
        )
    return result


def counts(cases):
    def named(c):
        if c["first_linked_reference_person_search_if_eligible"] is None:
            return None
        return c["immediate_named_link_query"]

    def repeats(c):
        a = c["window_audit"]["first_gold"]
        if not a or c["searches"] - a["step"] < 2:
            return None
        return a["further_distinct_queries"] >= 2

    measures = [
        (
            "reference_document_visible",
            "任意搜索至少一次返回标注文档；仅作描述，文档命中不等于答案字段可读。",
            lambda c: c["window_audit"]["first_gold"] is not None,
            "V01、V06 判错侧也见到了标注文档。",
        ),
        (
            "immediate_named_link_query",
            "人物识别题中首次出现把参考人物与一项辨别线索相连的可见资料后，下一搜点名该人物或其中作品，并核一个未明关系。只对这个事后可定位机会计数。",
            named,
            "V01 两侧都没有立即这样做；V04 成功侧也延迟。V02 失败侧未获同一人名，不能算错过。",
        ),
        (
            "first_gold_same_window_returned_twice_more",
            "首次所见标注文档的同一窗口，在其后至少两个不同于初次且彼此不同的实际查询中重现。",
            repeats,
            "V03 三个所求字段早已可读；V06 所需数量在重复窗口里缺失。V02 成功侧的第一份标注文档只出现一次。",
        ),
    ]
    rows = []
    for name, rule, classify, counter in measures:
        row = {"behavior_id": name, "rule": rule, "source_kind": "BCP_EXTERNAL"}
        eligible = {}
        for side, outcome in [("success", "correct"), ("failure", "incorrect")]:
            subset = [c for c in cases if c["outcome"] == outcome]
            ratings = [(c["case"], classify(c)) for c in subset]
            ids = {q for q, b in ratings if b is not None}
            yes = {q for q, b in ratings if b is True}
            row.update(
                {
                    f"eligible_{side}_qids": len(ids),
                    f"observed_{side}_qids": len(yes),
                    f"unknown_{side}_qids": 0,
                    f"no_opportunity_{side}_qids": len({q for q, b in ratings} - ids),
                    f"eligible_{side}_runs": sum(b is not None for _, b in ratings),
                    f"observed_{side}_runs": sum(b is True for _, b in ratings),
                    f"eligible_{side}_ids": "|".join(sorted(ids)),
                    f"observed_{side}_ids": "|".join(sorted(yes)),
                }
            )
            eligible[side] = ids
        row.update(
            {
                "same_qid_mixed_pairs": len(eligible["success"] & eligible["failure"]),
                "same_config_pairs": 0,
                "counterexamples": counter,
            }
        )
        rows.append(row)
    return rows


def inventory(cases, events):
    ids = scan_ids()
    grades = read(PRIVATE / "scores_private.json")
    overrides = read(PLAN / "grade_review.json")
    before = Counter(r["outcome"] for s in grades.values() for r in s.values())
    after = Counter(
        overrides.get(f"S{i:02}-{m}", [grades[q][m]["outcome"]])[0]
        for i, q in enumerate(ids, 1)
        for m in MODELS
    )
    traces = [load_trace(c["case"] + "-" + c["model"]) for c in cases]
    calls = [a for r in traces for a in r["calls"]]
    windows = defaultdict(set)
    for a in calls:
        for d in a["docs"]:
            windows[d["docid"]].add(d["window_sha256"])
    return {
        "source_run_rows": read(PRIVATE / "run_counts.json"),
        "locked_validation_n": 100,
        "screened_qids": len(ids),
        "screened_records": sum(after.values()),
        "auto_grades": dict(before),
        "semantic_reviewed": len(overrides),
        "screened_final_grades": dict(after),
        "strata_screened": read(PRIVATE / "strata.json"),
        "selected_qids": len({c["case"] for c in cases}),
        "selected_runs": len(cases),
        "selected_strata": dict(
            Counter(
                {
                    s: len({c["case"] for c in cases if c["stratum"] == s})
                    for s in {c["stratum"] for c in cases}
                }
            )
        ),
        "selected_outcomes": dict(Counter(c["outcome"] for c in cases)),
        "correct_support_labels": dict(
            Counter(c["support"] for c in cases if c["outcome"] == "correct")
        ),
        "focal_events": len(events),
        "original_tool_calls": len(calls),
        "tool_names": dict(Counter(a["name"] for a in calls)),
        "window_count_distribution": dict(Counter(len(a["docs"]) for a in calls)),
        "window_appearances": sum(len(a["docs"]) for a in calls),
        "unique_document_ids_across_selected_histories": len(windows),
        "max_window_versions_per_document_across_runs": max(map(len, windows.values())),
        "null_tool_returns": sum(a["visible"] is None for a in calls),
        "decode_errors": sum(bool(a["decode_error"]) for a in calls),
        "studied_source_kinds": {
            "BCP_EXTERNAL": {
                "complete_runs": len(cases),
                "same_condition_pairs": 0,
                "same_question_pairs": 6,
            },
            "FINDER_ORIGINAL_VAL": {
                "complete_runs": 0,
                "reason": "Author package has labels and experiences; no original val action logs found.",
            },
            "FINDER_NEW_LOCAL": {
                "complete_runs": 0,
                "see": "local_probes.redacted.jsonl",
                "conditions": "foreign_prefix=true; one next-decision draw per arm; no new retrieval",
            },
        },
        "screening": "Official aggregate leaderboard offers no per-run grade. Final-output-only grading; 3 uncertain record scores retained. The behavioral reviewer also performed the isolated grading, so blinding is procedural and not independent.",
        "visibility": "Only observed tool payloads, no full corpus texts and no reasoning contents. The window hash checks text bytes, the source hash checks the encrypted row inclusive of newline.",
        "comparability": "Same-question cross-model cases and single-draw local comparisons. The selected strata are unsuitable for estimating incidence in val100, test630 or FD0 failures.",
    }


def main():
    cases, events = cases_and_events()
    jsonl(PUBLIC / "cases.redacted.jsonl", cases)
    jsonl(PUBLIC / "decision_events.redacted.jsonl", events)
    jsonl(PUBLIC / "success_failure_pairs.jsonl", pairs(cases, events))
    rows = counts(cases)
    table(PUBLIC / "behavior_counts.csv", list(rows[0]), rows)
    dump(PUBLIC / "source_inventory.json", inventory(cases, events))
    print(f"{len(cases)} histories, {len(events)} focal events, {len(rows)} measures")


if __name__ == "__main__":
    main()
