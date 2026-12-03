"""Account for inspections and every isolated execution separately from actor tool attempts."""

import json

from common import jsonl, read, sha
from fd6_paths import FD, R, digest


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


def export():
    events = []
    executed = {}
    for directory, edition in [
        (FD / "diagnostics", "initial"),
        (FD / "resolved", "resolved"),
    ]:
        for path in sorted(directory.glob("*.observation.json")):
            ident = path.name.split(".")[0]
            ob = read(path)
            pred = read(directory / (ident + ".prediction.json"))
            key = (ident, digest(ob))
            # The corrected controller points to the identical original receipt when no check was re-executed.
            repeated = key in executed
            kind = (pred.get("check") or {}).get("kind")
            event = {
                "id": edition + "-" + ident,
                "attempt": ident,
                "edition": edition,
                "kind": kind,
                "reused_receipt": executed.get(key),
                "executed": not repeated
                and ("result" in ob or "accesses" in ob or "retrieval" in ob),
                "skipped": ob.get("skipped", False),
                "error": "error" in ob,
                "receipt_sha256": digest(ob),
                "input_sha256": digest(pred.get("check")),
                "visible_scope": "source_only",
                "execution_seconds": ob.get("controller_seconds", ob.get("seconds")),
                "accesses": len(ob.get("accesses", [])),
                "unique_document_reads": len(
                    {a["id"] for a in ob.get("accesses", []) if a["allowed"]}
                ),
                "original_ranges": len(ob.get("ranges", [])),
                "cost_usd": 0,
            }
            events.append(event)
            if not repeated:
                executed[key] = event["id"]
    jsonl(R / "diagnostic_operations.redacted.jsonl", events)
    routes = []
    for p in sorted((FD / "runs").glob("*.json")):
        r = read(p)
        for i, v in enumerate(r["routes"], 1):
            routes.append(
                dict(
                    id=f"{r['run']}-route{i}",
                    run=r["run"],
                    case=r["case"],
                    arm=r["arm"],
                    **v,
                    cost_usd=0,
                )
            )
    jsonl(R / "workflow_operations.redacted.jsonl", routes)
    early = []
    for p in sorted((FD / "diagnostics").glob("*.json")):
        if "." in p.stem:
            continue
        d = read(p)
        prop = read(FD / "diagnostics" / (d["id"] + ".proposal.json"))
        vals = prop.get("changes") or {}
        early.append(
            {
                "id": d["id"],
                "original_roles": [
                    k
                    for k, values in [
                        ("E", vals.get("experience") or vals.get("edits")),
                        ("T", vals.get("tools")),
                        ("W", vals.get("workflow")),
                    ]
                    if values
                ],
                "proposal_sha256": digest(prop),
                "original_decision": d["review"].get("decision"),
                "original_accepted": d["accepted"],
                "original_trial": d["trial"],
                "original_error_type": (d["problem"] or "").split(":")[0] or None,
                "initial_validation_sha256": digest(d),
            }
        )
    jsonl(R / "pre_correction_attempts.redacted.jsonl", early)
    time_records = []
    for p in sorted((FD / "runs").glob("*.json")):
        r = read(p)
        item = {
            "run": r["run"],
            "start_utc": r["start_utc"],
            "end_utc": r["end_utc"],
            "active_seconds": r["seconds"],
        }
        partial = FD / "system/interrupted_runs" / p.name
        if partial.exists():
            q = read(partial)
            item.update(
                first_start_utc=q["start_utc"],
                prior_active_seconds=q["seconds"],
                active_seconds=round(q["seconds"] + r["seconds"], 4),
            )
        time_records.append(item)
    jsonl(R / "run_times.jsonl", time_records)
    return {
        "checks": len(events),
        "physically_executed_checks": sum(x["executed"] for x in events),
        "diagnostic_searches": sum(
            x["executed"] and x["kind"] == "search" for x in events
        ),
        "diagnostic_primitive_attempts": sum(
            x["accesses"] for x in events if x["executed"]
        ),
        "routing_executions": len(routes),
    }
