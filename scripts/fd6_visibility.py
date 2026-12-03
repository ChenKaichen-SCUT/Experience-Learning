"""Post-seal reviewer match to pre-existing, located FD5 passages. No actor imports this module."""

import json
import re

from common import LOCAL, ROOT, jsonl, read, sha
from fd6_paths import FD, R
from fd6_score import blocks


def cross_arm(new, operations):
    """Compare the exact same correct field quotation across the six actual first attempts."""
    all_by_case = {}
    op_by_run = {}
    for op in operations:
        op_by_run.setdefault(op["run"], []).append(op)
    for r in new:
        sightings = {}
        for op in sorted(op_by_run.get(r["run"], []), key=lambda v: v["step"]):
            for rank, window in enumerate(op.get("ranked_windows", []), 1):
                sightings.setdefault(window["doc_sha256"], []).append(
                    [op["step"], rank]
                )
        obs = blocks(read(FD / "runs" / (r["run"] + ".json")))
        all_by_case.setdefault(r["case"], []).append((r, obs, sightings))

    exported = []
    for case, arms in all_by_case.items():
        quotes = {}
        for r, obs, _ in arms:
            if r["correct"] is not True or r["field"] != "supported":
                continue
            by_key = {b["key"]: b for b in obs}
            for w in r["witnesses"]:
                if w["role"] != "field":
                    continue
                lo, hi = w["within"]
                quote = by_key[w["key"]]["text"][lo:hi]
                assert sha(quote.encode()) == w["quote_sha256"]
                key = (w["doc_sha256"], w["quote_sha256"])
                entry = quotes.setdefault(key, {"quote": quote, "donors": set()})
                entry["donors"].add(r["arm"])
        for (doc, quote_hash), entry in sorted(quotes.items()):
            for r, obs, sightings in arms:
                source_events = sightings.get(doc, [])
                hit = next((b for b in obs if entry["quote"] in b["text"]), None)
                exported.append(
                    {
                        "case": case,
                        "arm": r["arm"],
                        "run": r["run"],
                        "donor_arms": sorted(entry["donors"]),
                        "doc_sha256": doc,
                        "quote_sha256": quote_hash,
                        "quote_characters": len(entry["quote"]),
                        "source_ranked_returns": len(source_events),
                        "first_source_return_step_rank": source_events[0]
                        if source_events
                        else None,
                        "earliest_verbatim_key": hit["key"] if hit else None,
                        "earliest_verbatim_kind": hit["kind"] if hit else None,
                    }
                )
    jsonl(R / "new_cross_arm_visibility.jsonl", exported)


def normalized(text):
    return " ".join(text.casefold().split())


def audit():
    if not (FD / "system/new_first_answers.json").is_file():
        raise RuntimeError(
            "Reviewer opens passage annotations only after all actor first answers"
        )
    from fd4_tools import reader

    old = [
        json.loads(s)
        for s in (ROOT / "reports/fd5/visibility_audit.redacted.jsonl")
        .read_bytes()
        .splitlines()
    ]
    sources = {
        "T07": "T07-O-s01",
        "T02": "T02-O-s02",
        "F03": "F03-A-u01",
        "F02": "F02-C-u02",
    }
    result = []
    for c, ident in sources.items():
        z = next(x for x in old if x["receipt"] == ident)
        stage = "fd3" if c.startswith("T") else "fd5"
        receipt = read(LOCAL / stage / "retrievals" / (ident + ".json"))
        did = str(receipt["docs"][z["rank"] - 1]["docid"])
        body = reader()[0].get(did)
        assert sha(body.encode()) == z["source_sha256"]
        p = z["located_passages"][0]
        lo, hi = p["source_char_range"]
        passage = body[lo:hi]
        assert sha(passage.encode()) == p["passage_sha256"]
        target = read(FD / "scoring" / (c + ".gold.json"))["target"].strip()
        hit = re.search(re.escape(target), passage, re.IGNORECASE)
        anchor = (
            passage[max(0, hit.start() - 40) : min(len(passage), hit.end() + 40)]
            if hit
            else passage
        )
        for f in sorted((FD / "runs").glob("*.json")):
            r = read(f)
            if r["case"] != c:
                continue
            ob = blocks(r)
            matching = [o for o in ob if o["doc"] == did or did in o["accesses"]]
            full = next(
                (o for o in matching if normalized(passage) in normalized(o["text"])),
                None,
            )
            fragment = next(
                (o for o in matching if normalized(anchor) in normalized(o["text"])),
                None,
            )
            accessed = [
                x["id"]
                for x in r["ops"]
                if any(
                    a["allowed"] and a["id"] == did
                    for a in read(FD / "receipts" / (x["id"] + ".json")).get(
                        "accesses", []
                    )
                )
            ]
            result.append(
                {
                    "run": r["run"],
                    "case": c,
                    "arm": r["arm"],
                    "source_characters": [lo, hi],
                    "old_start_token": p["start_source_token"],
                    "expected_passage_sha256": p["passage_sha256"],
                    "anchor_sha256": sha(anchor.encode()),
                    "required_field_verbatim_in_anchor": bool(hit),
                    "old_document_visible": bool(matching),
                    "source_access_operations": accessed,
                    "first_whole_passage": full["key"] if full else None,
                    "first_anchor": fragment["key"] if fragment else None,
                    "source_kind": fragment["kind"] if fragment else None,
                }
            )
    jsonl(R / "historical_passage_visibility.jsonl", result)
    return result
