"""Reconstruct observed evidence opportunities from each trajectory's own receipts."""

from collections import Counter
from functools import lru_cache

from common import jsonl
from fd9_common import FD, R, digest, norm, read, sha
from fd9_score import blocks


@lru_cache(maxsize=196)
def timeline(rid):
    run = read(FD / "runs" / (rid + ".json"))
    g = read(FD / "scoring" / (rid + ".verified.json"))
    obs = blocks(run)
    index = {b["key"]: b for b in obs}
    witnesses = []
    for w in g["witnesses"]:
        b = index[w["key"]]
        q = b["text"][slice(*w["within"])]
        assert (
            sha(q.encode()) == w["quote_sha256"] and digest(b["doc"]) == w["doc_sha256"]
        )
        witnesses.append({**w, "quote": q, "doc": b["doc"]})
    steps = []
    for op in run["ops"]:
        rec = read(FD / "receipts" / (op["id"] + ".json"))
        arg = rec["request"]["args"]
        steps.append(
            {
                "id": op["id"],
                "turn": op["turn"],
                "step": op["step"],
                "name": op["name"],
                "ok": op["ok"],
                "arg_sha256": op["args_sha256"],
                "visible_sha256": op["visible_sha256"],
                "query_sha256": sha(arg["query"].encode())
                if isinstance(arg.get("query"), str)
                else None,
                "doc_sha256": digest(arg["docid"]) if "docid" in arg else None,
                "page": arg.get("page", 0) if op["name"] == "read_document" else None,
                "ranked_docs": [digest(str(d["docid"])) for d in rec.get("docs", [])],
            }
        )
    return run, g, obs, witnesses, steps


def first_match(obs, witness):
    hits = [
        b
        for b in obs
        if b["doc"] == witness["doc"] and norm(witness["quote"]) in norm(b["text"])
    ]
    return min(hits, key=lambda b: (b["step"], b["rank"] or 0)) if hits else None


def light(b):
    return (
        None
        if not b
        else {k: b[k] for k in ("key", "kind", "step", "turn", "page", "rank")}
    )


def profile(rid):
    r, g, obs, ws, steps = timeline(rid)
    field = [w for w in ws if w["role"] == "field"]
    firsts = [first_match(obs, w) for w in field]
    f = min(
        (b for b in firsts if b),
        key=lambda b: (b["step"], b["rank"] or 0),
        default=None,
    )
    earlier = next(
        (
            x
            for x in steps
            if f and digest(f["doc"]) in x["ranked_docs"] and x["turn"] < f["turn"]
        ),
        None,
    )
    reads = [x for x in steps if x["name"] == "read_document"]
    return {
        "case": r["case"],
        "run": rid,
        "correct": g["correct"],
        "field": g["field"],
        "relations": g["relations"],
        "first_field": light(f) if g["field"] == "supported" else None,
        "first_field_quote_candidate": light(f),
        "winning_doc_returned_on_earlier_turn": earlier["id"] if earlier else None,
        "distinct_seen_docs": len({b["doc"] for b in obs}),
        "read_operations": len(reads),
        "distinct_read_documents": len(
            {x["doc_sha256"] for x in reads if x["doc_sha256"]}
        ),
        "later_pages_read": sum(
            type(x["page"]) is int and x["page"] > 0 and x["ok"] for x in reads
        ),
        "repeated_query_operations": sum(
            n - 1
            for n in Counter(
                x["query_sha256"] for x in steps if x["query_sha256"]
            ).values()
        ),
        "repeated_identical_page_operations": sum(
            n - 1
            for n in Counter(
                (x["doc_sha256"], x["page"]) for x in reads if x["ok"]
            ).values()
        ),
        "tool_errors": sum(not x["ok"] for x in steps),
        "ordinary_terminal": r["status"],
        "operations": r["operations"],
        "scored_witness_count": len(g["witnesses"]),
        "field_evidence_at_stop": g["field"] == "supported",
        "relations_at_stop": g["relations"],
    }


def reference_alignment(selected, other):
    a, ga, oa, wa, sa = timeline(selected)
    b, gb, ob, _wb, sb = timeline(other)
    assert a["case"] == b["case"]
    e = []
    for w in wa:
        if w["role"] != "field" or ga["field"] != "supported":
            continue
        s = first_match(oa, w)
        o = first_match(ob, w)
        if not s:
            continue
        doc = w["doc_sha256"]
        retrieved = next((k for k in sb if doc in k["ranked_docs"]), None)
        read_source = [
            k
            for k in sb
            if k["name"] == "read_document" and k["doc_sha256"] == doc and k["ok"]
        ]
        own_earlier = [
            k["id"] for k in sa if k["turn"] < s["turn"] and doc in k["ranked_docs"]
        ]
        # Match comparable observed decision boundaries, without crediting a same-batch return.
        other_anchor = (
            o["turn"]
            if o
            else read_source[0]["turn"]
            if read_source
            else retrieved["turn"] + 1
            if retrieved
            else min(s["turn"], max(1, b["turns"]))
        )
        prior_a = [x for x in oa if x["turn"] < s["turn"]]
        prior_b = [x for x in ob if x["turn"] < other_anchor]
        common_d = sorted(
            {digest(x["doc"]) for x in prior_a} & {digest(x["doc"]) for x in prior_b}
        )
        common_t = sorted(
            {sha(x["text"].encode()) for x in prior_a}
            & {sha(x["text"].encode()) for x in prior_b}
        )
        e.append(
            {
                "reference_field_quote_sha256": w["quote_sha256"],
                "source_chars": w["source_chars"],
                "doc_sha256": doc,
                "reference_first": light(s),
                "reference_doc_visible_in_prior_turn": own_earlier,
                "other_first_exact_witness": light(o),
                "other_first_retrieval": None
                if not retrieved
                else {
                    "id": retrieved["id"],
                    "turn": retrieved["turn"],
                    "rank": retrieved["ranked_docs"].index(doc) + 1,
                },
                "other_same_source_read": [
                    {k: x[k] for k in ("id", "turn", "step", "page")}
                    for x in read_source
                ],
                "other_applicable_state_turn": other_anchor,
                "shared_prior_doc_count": len(common_d),
                "shared_prior_docset_sha256": digest(common_d),
                "shared_prior_exact_window_count": len(common_t),
                "shared_prior_exact_windowset_sha256": digest(common_t),
                "other_opportunity": "same_source_exact_field_visible"
                if o
                else "same_document_seen_quote_not_exposed"
                if retrieved
                else "reference_source_not_recalled",
                "other_independent_field_judgment": gb["field"],
            }
        )
    common_prefix = 0
    for x, y in zip(sa, sb):
        if (x["name"], x["arg_sha256"], x["visible_sha256"]) != (
            y["name"],
            y["arg_sha256"],
            y["visible_sha256"],
        ):
            break
        common_prefix += 1

    def first_diff(seq):
        return (
            {
                k: seq[common_prefix][k]
                for k in ("id", "name", "turn", "step", "arg_sha256", "visible_sha256")
            }
            if common_prefix < len(seq)
            else None
        )

    return {
        "case": a["case"],
        "reference": selected,
        "other": other,
        "reference_profile": profile(selected),
        "other_profile": profile(other),
        "common_exact_initial_operations": common_prefix,
        "reference_first_divergence": first_diff(sa),
        "other_first_divergence": first_diff(sb),
        "field_alignments": e,
        "other_independent_field": gb["field"],
        "other_independent_relations": gb["relations"],
        "interpretation": "Presence is literal in a returned window of this branch. Absence of an exact quote alone cannot exclude equivalent wording or another source. Several queries in one decision share the same pre-return state.",
    }


def source_audit(source, pairs):
    jsonl(
        R / "source_trajectory_profiles.jsonl",
        [profile(r["run"]) for r in source if r["started"]],
    )
    mixes = []
    for r in pairs:
        for p in r["pairs"]:
            mixes.append(
                {"pair": p["id"], **reference_alignment(p["success"], p["failure"])}
            )
    jsonl(R / "source_contrasts.redacted.jsonl", mixes)
    return mixes


def audit_all(source, new, pairs, comparisons):
    mixes = source_audit(source, pairs)
    jsonl(
        R / "new_trajectory_profiles.jsonl",
        [profile(r["run"]) for r in new if r["started"]],
    )
    deep = []
    for comp in ("L-K", "L-F"):
        left, right = comp.split("-")
        groups = comparisons["paired"][comp]["case_ids"]
        for outcome, all_c in groups.items():
            if outcome == "unknown":
                continue
            cases = (
                all_c
                if outcome in ("rescued", "regressed")
                else all_c[:4]
                if comp == "L-K"
                else []
            )
            for c in cases:
                a, b = (left, right) if outcome != "regressed" else (right, left)
                deep.append(
                    {
                        "contrast": comp,
                        "outcome": outcome,
                        **reference_alignment(c + "-" + a, c + "-" + b),
                    }
                )
    jsonl(R / "new_behavior_evidence.redacted.jsonl", deep)
    return mixes, deep
