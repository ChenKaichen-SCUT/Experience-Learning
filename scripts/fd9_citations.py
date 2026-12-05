"""Retrospective lookup of explicit receipt IDs with prose suffixes, without changing any learned asset."""

import json
import re

from common import jsonl
from fd9_common import FD, R, digest, norm, read, sha, source_seal


def audit(destination=R):
    source_seal()
    rows = []
    for kind in ("compare", "reflect"):
        for p in sorted((FD / "learning").glob(kind + "-*.json")):
            v = read(p)
            pair = v["pair"]
            sides = {pair["success"]: "correct", pair["failure"]: "incorrect"}
            spans = []
            for w in v["raw"].get("evidence", []):
                if not isinstance(w, dict):
                    continue
                key = w.get("event")
                q = w.get("exact_quote")
                if (
                    not isinstance(key, str)
                    or not isinstance(q, str)
                    or len(q.strip()) < 4
                ):
                    continue
                matches = list(
                    re.finditer(
                        r"(?<![\w-])(S\d{2}-r[123])-u(\d{2})(?:-r(\d+))?(?![\w-])", key
                    )
                )
                if len(matches) != 1:
                    continue
                hit = matches[0]
                rid, num, rank = hit.groups()
                if rid not in sides:
                    continue
                stem = rid + "-u" + num
                src = FD / "receipts" / (stem + ".json")
                if not src.is_file():
                    continue
                rec = read(src)
                if not rec.get("ok"):
                    continue
                named_rank = re.search(r"\brank\s*#?\s*(\d+)", key, re.IGNORECASE)
                named_doc = re.search(r"\bdocid\s*[:=#]?\s*(\d+)\b", key, re.IGNORECASE)
                if rank and named_rank and int(rank) != int(named_rank[1]):
                    continue
                expected = int(rank or named_rank[1]) if rank or named_rank else None
                if rec["request"]["name"] == "search":
                    obs = [
                        (i, str(d["docid"]), d["snippet"])
                        for i, d in enumerate(rec["docs"], 1)
                    ]
                else:
                    body = json.loads(rec["text"])
                    obs = [(None, str(body["docid"]), body["text"])]
                good = [
                    (i, d)
                    for i, d, t in obs
                    if (expected is None or expected == i)
                    and (not named_doc or str(named_doc[1]) == d)
                    and norm(q) in norm(t)
                ]
                if len(good) == 1:
                    i, d = good[0]
                    spans.append(
                        {
                            "side": sides[rid],
                            "event": stem,
                            "rank": i,
                            "doc_sha256": digest(d),
                            "quote_sha256": sha(q.encode()),
                            "visible_sha256": sha(rec["text"].encode()),
                        }
                    )
            rows.append(
                {
                    "id": v["id"],
                    "role": kind,
                    "original_grounded": v["grounded"],
                    "original_admitted": v["admit"],
                    "audit_both_sides": {x["side"] for x in spans}
                    == {"correct", "incorrect"},
                    "verified": spans,
                }
            )
    jsonl(destination / "citation_audit.redacted.jsonl", rows)
    return rows
