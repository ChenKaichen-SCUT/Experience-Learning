"""Redact task tool receipts without losing source ranges or executed-code hashes."""

import json
from fd7_paths import FD, read, sha, digest


def public_operation(op):
    rec = read(FD / "receipts" / (op["id"] + ".json"))
    args = rec["request"]["args"]
    access = [
        {
            "allowed": a["allowed"],
            "doc_sha256": digest(a["id"]),
            "source_sha256": a["source_sha256"],
        }
        for a in rec.get("accesses", [])
    ]
    ranges = rec.get("ranges", [])
    sample = [ranges[i] for i in sorted({0, len(ranges) - 1})] if ranges else []
    result = "delivered" if op["ok"] else "tool_error"
    if rec.get("code_sha256") and op["ok"]:
        value = json.loads(rec["text"]).get("result")
        if isinstance(value, dict) and (value.get("error") or value.get("ok") is False):
            result = "program_returned_error"
    detail = {
        "returned_bytes": len(rec["text"].encode()),
        "outcome": result,
        "argument_types": sorted(type(v).__name__ for v in args.values()),
        "source_accesses": access,
        "source_ranges_sha256": digest(ranges),
        "range_examples": [
            {"doc_sha256": digest(v["doc"]), "chars": v["chars"], "sha256": v["sha256"]}
            for v in sample
        ],
    }
    if "docs" in rec:
        detail["ranked_windows"] = [
            {
                "doc_sha256": digest(str(d["docid"])),
                "window_sha256": sha(d["snippet"].encode()),
            }
            for d in rec["docs"]
        ]
    if rec.get("code_sha256"):
        detail["executed_code_sha256"] = rec["code_sha256"]
    if "tokens" in rec:
        detail["original_token_range"] = rec["tokens"]
    return {**op, **detail}
