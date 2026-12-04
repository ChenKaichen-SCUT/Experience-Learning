"""Explanatory analyses after sealing. Keep historical design tests and new natural use separate."""

import csv
from collections import Counter, defaultdict
from itertools import combinations

from common import jsonl
from fd4_tools import reader
from fd8_common import (
    AUX,
    FD,
    READERS,
    R,
    array,
    digest,
    read,
    sha,
)
from fd8_compare import semantics
from fd8_metrics import length
from fd8_offline import examine_b
from fd8_tools import unbox


def offline_details():
    docs = read(FD / "reviewer/witnesses.json")
    by = defaultdict(list)
    for x in array(R / "offline_calls.redacted.jsonl"):
        if x["condition"] == "L1":
            by[(x["case"], x["instance"], x["arm"])].append(x)
    pairs = []
    economy = {}
    native = array(R / "offline_replay.jsonl")
    for arm in (*READERS, *AUX):
        n = covered = exhausted = payload = repeat = trunc = 0
        per = []
        for c, ds in docs.items():
            if c == "T07" or ds[0]["kind"] != "hidden_required":
                continue
            d = ds[0]
            calls = by[c, d["instance"], arm]
            w = {s["sha256"] for s in d["spans"] if s["role"] == "field"}
            seen = set()
            first = None
            sampled = []
            for x in calls:
                seen.update(x["field_spans"])
                payload += x["tokens"]
                n += 1
                repeat += x["repeat_wire"]
                trunc += x["internal_truncation"]
                if first is None and w <= seen:
                    first = x["attempt"]
                receipt = read(FD / "offline" / (x["id"] + ".json"))
                sampled.extend(
                    r["chars"]
                    for r in receipt.get("ranges", [])
                    if r["doc"] == d["doc"]
                )
            covered += len(w & seen)
            exhausted += first is None and len(calls) == 4
            per.append(
                {
                    "case": c,
                    "first_fully_covered_call": first,
                    "calls": len(calls),
                    "unique_authenticated_source_chars_lower_bound": int(
                        length(sampled)
                    ),
                    "total_authenticated_span_chars_with_repeats": sum(
                        b - a for a, b in sampled
                    ),
                    "native_tokens": sum(v["tokens"] for v in calls),
                }
            )
        economy[arm] = {
            "questions": len(per),
            "native_calls": n,
            "distinct_fields": covered,
            "payload_tokens": payload,
            "distinct_field_spans_per_1000_payload_tokens": 1000 * covered / payload
            if payload
            else None,
            "exhausted_four_without_field": exhausted,
            "native_internal_truncations": trunc,
            "exact_return_repeats": repeat,
            "per_question": per,
        }
    with (R / "offline_pairs.csv").open(encoding="utf8") as stream:
        rows = list(csv.DictReader(stream))
    for a, b in combinations(READERS, 2):
        for col in ("hit1", "hit4", "hit4_4096", "hit4_1024"):
            counter = Counter()
            for c in read(R / "offline_summary.json")["non_source_hidden_questions"]:
                get = lambda arm, c=c, col=col: (
                    next(x for x in rows if x["case"] == c and x["arm"] == arm)[col]
                    == "True"
                )
                counter[semantics(get(a), get(b))] += 1
            pairs.append(
                {"left": a, "right": b, "metric": col, "outcomes": dict(counter)}
            )
    return {
        "primary_native_efficiency": economy,
        "paired_hidden_only": pairs,
        "historical_anchor_calls": len(native),
    }


def fresh_mechanisms(runs):
    corpus, _ = reader()
    visibility = array(R / "new_cross_arm_visibility.jsonl")
    evidence = array(R / "new_task_evidence.jsonl")
    confirmed_hidden = {
        x["case"] for x in array(R / "reading_rescue_review.jsonl") if x["confirmed"]
    }
    wits = defaultdict(dict)
    for v in evidence:
        for w in v["witnesses"]:
            if w["role"] == "field":
                wits[v["case"]][(w["doc_sha256"], tuple(w["source_chars"]))] = w
    structural = []
    b_calls = []
    attribution = []
    for r in runs:
        if r["phase"] not in ("core", "reserve"):
            continue
        rid = r["run"]
        c = r["case"]
        a = r["arm"]
        gr = read(FD / "scoring" / (rid + ".verified.json"))
        target_docs = {k[0] for k in wits[c]}
        searched = set()
        requested = set()
        signals = []
        ids = []
        for o in r["ops"]:
            rec = read(FD / "receipts" / (o["id"] + ".json"))
            ids.append({"id": o["id"], "wire_sha256": o["visible_sha256"]})
            if o["name"] == "search" and o["ok"]:
                searched.update(digest(str(d["docid"])) for d in rec["docs"])
                continue
            args = rec["request"]["args"]
            did = args.get("docid")
            if did and o["name"] in ("read_document", "inspect_seen_document"):
                requested.add(digest(did))
            if not did or a != "G-B" or o["name"] != "read_document" or not rec["ok"]:
                continue
            result = unbox(rec["text"])
            if not isinstance(result, str) or result.startswith(
                ("ERROR:", "Document not visible")
            ):
                continue
            doc_key = str(did).strip()
            body = corpus.get(doc_key)
            if not body or not body.strip():
                continue
            profile = examine_b(body, args, result, None)
            no_match = profile["pattern_present"] and profile["matched_lines"] == 0
            if profile["truncated"] or no_match:
                signals.append(o["id"])
            b_calls.append(
                {
                    "run": rid,
                    "case": c,
                    "op_id": o["id"],
                    "doc_sha256": digest(doc_key),
                    "source_sha256": sha(body.encode()),
                    "visible_sha256": o["visible_sha256"],
                    "final_correct": gr["correct"],
                    "has_verified_field_source": digest(doc_key) in target_docs,
                    "no_match": no_match,
                    **profile,
                }
            )
            for (dh, span), w in wits[c].items():
                if dh != digest(doc_key):
                    continue
                quote = body[slice(*span)]
                z = examine_b(body, args, result, quote)
                structural.append(
                    {
                        "case": c,
                        "arm": a,
                        "op_id": o["id"],
                        "source_sha256": sha(body.encode()),
                        "quote_sha256": sha(quote.encode()),
                        "source_char_span": list(span),
                        "visible_sha256": o["visible_sha256"],
                        "final_correct": gr["correct"],
                        "already_in_search": any(
                            x["run"] == rid
                            and x["doc_sha256"] == dh
                            and x["first_kind"] == "search"
                            for x in visibility
                        ),
                        "single_line_beyond_max": z["lines"] == 1 and span[0] >= 20000,
                        **z,
                    }
                )
        visible = [
            x for x in visibility if x["run"] == rid and x["first_same_source_key"]
        ]
        if gr["correct"] is None:
            label = "technical_unknown"
        elif gr["correct"] and gr["field"] == "supported":
            label = "supported_correct"
        elif gr["correct"]:
            label = "correct_with_" + gr["field"] + "_field_support"
        elif a == "O" and c in confirmed_hidden:
            label = "verified_field_outside_O_windows_of_its_retrieved_source"
        elif gr["field"] == "supported" and gr["correct"] is False:
            label = "sufficient_field_visible_wrong_answer"
        elif target_docs and not target_docs & searched:
            label = "no_other_verified_field_source_retrieved"
        elif target_docs & searched and not requested & target_docs and a != "O":
            label = "verified_source_retrieved_but_not_opened"
        elif target_docs & requested and not visible:
            label = "opened_source_without_same_verified_passage"
        else:
            label = "unresolved_or_alternate_evidence"
        attribution.append(
            {
                "case": c,
                "arm": a,
                "run": rid,
                "classification": label,
                "is_exclusive_causal_label": False,
                "correct": gr["correct"],
                "field": gr["field"],
                "relations": gr["relations"],
                "known_sources_in_seen": sorted(target_docs & searched),
                "known_sources_opened": sorted(target_docs & requested),
                "b_feedback_operations": sorted(set(signals)),
                "ops": ids,
            }
        )
    jsonl(R / "new_b_source_probes.jsonl", structural)
    jsonl(R / "new_b_call_structure.jsonl", b_calls)
    jsonl(R / "new_failure_attribution.jsonl", attribution)
    return structural, attribution
