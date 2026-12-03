"""Authenticate old wire messages against immutable FD2/FD3 ledger rows."""

import json
import sqlite3
from contextlib import closing

from common import canonical, read, sha
from fd3_resume import decode_boundary
from fd3_run import wire_messages
from fd4_paths import HIST, OLD, P


def history(case):
    return OLD if case.startswith("V") else HIST


def old_rows(folder, kind):
    uri = (folder / "ledger/attempts.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        return [
            json.loads(v)
            for (v,) in conn.execute(
                "SELECT value FROM attempts WHERE kind=? ORDER BY rowid", (kind,)
            )
        ]


def boundary_spec(case, decision):
    root = history(case)
    row = next(r for r in old_rows(root, "http") if r["id"] == decision)
    original = root / "http" / (decision + ".request.json")
    if (row.get("arm"), row.get("case"), row["purpose"]) != (
        "O",
        case,
        "actor",
    ) or row.get("checkpoint_seen"):
        raise ValueError("Not an unmodified original decision")
    if sha(original.read_bytes()) != row["request_sha256"]:
        raise ValueError("Changed private original")
    req = read(original)
    decoded, turn, search, docs = decode_boundary(req["messages"])
    digest = sha(canonical(wire_messages(decoded)))
    if digest != row["base_prefix_sha256"] or turn != row["turn"] - 1:
        raise ValueError("Boundary differs")
    prior = [
        r
        for r in old_rows(root, "search")
        if r.get("case") == case
        and r.get("arm") == "O"
        and r["status"] == "ok"
        and r["finished_utc"] <= row["start_utc"]
    ]
    visible = [
        sha(m["content"].encode()) for m in req["messages"] if m["role"] == "tool"
    ]
    if len(prior) != search or visible != [r["visible_sha256"] for r in prior]:
        raise ValueError("Unverified historical tool messages")
    spec = {
        "case": case,
        "decision_id": decision,
        "prefix_sha256": digest,
        "used_decisions": turn,
        "used_searches": search,
        "request_sha256": row["request_sha256"],
    }
    return spec, (decoded, turn, search, docs)


def fixed_item(case):
    if case in ("T07", "T02"):
        return next(
            i for i in read(P / "visibility_plan.json")["cases"] if i["case"] == case
        )
    if case == "T03":
        return read(P / "relation_plan.json")["primary"]
    return read(P / "relation_control.json")["state"]


def get_boundary(case):
    plan = fixed_item(case)
    actual, boundary = boundary_spec(case, plan["decision_id"])
    if actual != plan:
        raise ValueError("Frozen prefix differs")
    return actual, boundary
