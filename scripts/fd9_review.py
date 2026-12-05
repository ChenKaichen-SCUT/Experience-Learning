"""Build private reviewer dossiers from completed receipts. Never supplied to actors."""

import argparse
from collections import defaultdict

from fd9_common import (
    FD,
    P,
    digest,
    gold,
    lock,
    manifest,
    question,
    read,
    require_seal,
    verified_asset,
)
from fd9_evidence import timeline


def dossier(case):
    source = case.startswith("S")
    if source:
        assert any(r["case"] == case for r in read(P / "source_seal.json")["rows"])
    else:
        verified_asset()
        require_seal("validation")
        read(FD / "system/validation-grades.json")
    slot = next(r for r in manifest()["cases"] if r["case"] == case)
    out = {
        "case": case,
        "question": question(case),
        "grading_reference": gold(case),
        "branches": [],
    }
    from fd2_upstream import evaluation

    for a in slot["order"]:
        rid = case + "-" + a
        r, g, obs, ws, ops = timeline(rid)
        events = []
        by_event = defaultdict(list)
        for w in ws:
            by_event[w["first"]["step"]].append(
                {
                    "role": w["role"],
                    "source_alias": w["doc_sha256"][:12],
                    "quote": w["quote"],
                    "page": w["first"]["page"],
                    "rank": w["first"]["rank"],
                    "turn": w["first"]["turn"],
                }
            )
        for o in ops:
            rec = read(FD / "receipts" / (o["id"] + ".json"))
            arg = rec["request"]["args"]
            z = {
                k: o[k] for k in ("id", "step", "turn", "name", "ok", "visible_sha256")
            }
            if o["name"] == "search":
                z["query"] = arg.get("query")
                z["ranked_source_aliases"] = [d[:12] for d in o["ranked_docs"]]
            else:
                z["page"] = o["page"]
                z["document_alias"] = o["doc_sha256"][:12] if o["doc_sha256"] else None
            if by_event[o["step"]]:
                z["first_field_or_relation_receipts"] = by_event[o["step"]]
            if not o["ok"]:
                z["tool_error"] = rec["text"][:300]
            events.append(z)
        out["branches"].append(
            {
                "run": rid,
                "arm": r["arm"],
                "answer_score": g["correct"],
                "field": g["field"],
                "relations": g["relations"],
                "status": r["status"],
                "operations": r["operations"],
                "decisions": r["turns"],
                "ordinary_final": r["final"],
                "extracted_answer": evaluation("answer_extract").extract_exact_answer(
                    r["final"]
                )
                if r["final"]
                else None,
                "events": events,
                "source_payload_proof": digest(obs),
            }
        )
    lock(FD / "reviewer" / ("dossier-" + case + ".json"), out)
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("case")
    x = dossier(p.parse_args().case)
    print(x["case"], len(x["branches"]), "private branch dossiers")
