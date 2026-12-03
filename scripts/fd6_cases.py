"""Authenticate original request, response and tool bytes; separate reviewer from executor."""

import json
import sqlite3
import subprocess
from contextlib import closing
from functools import lru_cache

from common import LOCAL, read, sha
from fd3_run import wire_messages
from fd4_history import boundary_spec
from fd5_wire import replay
from fd6_paths import (
    FD,
    HIST,
    LEARN,
    MANUAL,
    REPLAY,
    TRANSFER,
    VENDOR,
    P,
    digest,
    immutable,
    initialize,
)


@lru_cache
def ledger(stage):
    uri = (LOCAL / stage / "ledger/attempts.sqlite").as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        return {
            v["id"]: v
            for (s,) in db.execute("SELECT value FROM attempts ORDER BY rowid")
            for v in [json.loads(s)]
        }


def verified(stage, ident, kind):
    p = LOCAL / stage / "http" / (ident + "." + kind + ".json")
    r = ledger(stage)[ident]
    expected = r["request_sha256" if kind == "request" else "private_response_sha256"]
    if sha(p.read_bytes()) != expected:
        raise ValueError("Historical wire bytes changed")
    return read(p)


def ordinary(m):
    return {
        k: v
        for k, v in m.items()
        if k in ("role", "content", "tool_calls", "tool_call_id")
    }


def boundary(case):
    stage, arm, t = HIST[case]
    rid = case + "-" + arm
    ident = rid + f"-t{t:02d}"
    req = verified(stage, ident, "request")
    if stage == "fd3":
        spec, (m, turns, used, seen) = boundary_spec(case, ident)
        assert spec["request_sha256"] == ledger(stage)[ident]["request_sha256"]
        assert wire_messages(m) == req["messages"] and turns == t - 1
        last = m[-1].tool_call_id
        searches = used
    else:
        b = replay(case, arm, stop_before=t, ledger=ledger(stage))
        assert b.wire == req["messages"] and b.turns == t - 1
        turns, used, seen, last, searches = (
            b.turns,
            b.used,
            b.seen,
            b.last_search_id,
            b.searches,
        )
    response = verified(stage, ident, "response") if case in REPLAY else None
    if response:
        choice = response["choices"][0]
        assert (
            choice["finish_reason"] == "tool_calls"
            and not choice["message"].get("content")
            and choice["message"].get("tool_calls")
        )
    return {
        "wire": req["messages"],
        "turns": turns,
        "used": used,
        "seen": sorted(map(str, seen)),
        "last": last,
        "searches": searches,
        "schemas": req["tools"],
        "fixed": response,
        "request_sha256": ledger(stage)[ident]["request_sha256"],
    }


def packet(case):
    if case not in LEARN:
        raise ValueError("Held out from learning")
    stage, arm, _ = HIST[case]
    base = LOCAL / stage
    rid = case + "-" + arm
    result = read(base / "runs" / (rid + ".trajectory.json"))
    judge = read(base / "scoring" / (rid + ".judgment.json"))
    assert judge["trajectory_sha256"] == sha(
        (base / "runs" / (rid + ".trajectory.json")).read_bytes()
    )
    events = []
    for t in range(1, result["turns"] + 1):
        ident = rid + f"-t{t:02d}"
        request = verified(stage, ident, "request")
        choice = verified(stage, ident, "response")["choices"][0]
        msg = ordinary(choice["message"])
        calls = msg.get("tool_calls") or []
        next_id = rid + f"-t{t + 1:02d}" if t < result["turns"] else rid + "-close"
        outputs = []
        if next_id in ledger(stage):
            following = verified(stage, next_id, "request")["messages"]
            actual = request["messages"]
            assert following[: len(actual)] == actual
            tail = following[len(actual) :]
            assert ordinary(tail[0]) == msg
            outputs = [ordinary(x) for x in tail[1:] if x["role"] == "tool"]
            assert [c["id"] for c in calls] == [x["tool_call_id"] for x in outputs]
        events.append(
            {
                "event": t,
                "assistant": msg,
                "finish_reason": choice["finish_reason"],
                "tool_responses": outputs,
                "requested": len(calls),
                "returned": len(outputs),
            }
        )
    # Authenticate *every* visible tool return to a stored operation, allowing only official cap denials.
    expected = []
    for row in ledger(stage).values():
        if (
            row["kind"] in ("search", "read")
            and row["id"].startswith(rid + "-")
            and row.get("visible_sha256")
        ):
            path = base / "retrievals" / (row["id"] + ".json")
            item = read(path)
            assert sha(item["tool_str"].encode()) == row["visible_sha256"]
            expected.append(row["visible_sha256"])
    got = [
        sha(x["content"].encode())
        for e in events
        for x in e["tool_responses"]
        if x["content"]
        != "(search budget exhausted; please answer with what you have.)"
    ]
    assert sorted(got) == sorted(expected)
    if (base / "http" / (rid + "-close.response.json")).exists():
        choice = verified(stage, rid + "-close", "response")["choices"][0]
        events.append(
            {
                "event": "budget_final",
                "assistant": ordinary(choice["message"]),
                "finish_reason": choice["finish_reason"],
            }
        )
    q = read(base / "runs" / (case + ".input.json"))["question"]
    first = verified(stage, rid + "-t01", "request")
    source = subprocess.check_output(
        ["git", "-C", str(VENDOR), "show", "HEAD:src/search_ttl/agent/search_agent.py"]
    ).decode()
    return {
        "case_alias": "case-" + digest(["fd6-packet", case])[:10],
        "task": q,
        "outcome_feedback": "unscored/contract_event"
        if case in REPLAY
        else "correct"
        if judge["correct"]
        else "incorrect",
        "trajectory": events,
        "current_tool_schemas": first["tools"],
        "current_experience": "" if arm == "B" else MANUAL.read_text(encoding="utf8"),
        "harness_sources": {"search_agent.py": source},
        "observable_runtime_events": {
            "status": result["status"],
            "regular_decisions": result["turns"],
        },
    }


def setup():
    initialize()
    records = {}
    for case in (*LEARN, *TRANSFER):
        stage, _, t = HIST[case]
        b = boundary(case)
        immutable(FD / "cases" / (case + ".boundary.json"), b)
        base = LOCAL / stage
        immutable(
            FD / "cases" / (case + ".input.json"),
            {"question": read(base / "runs" / (case + ".input.json"))["question"]},
        )
        immutable(
            FD / "scoring" / (case + ".gold.json"),
            {"target": read(base / "scoring" / (case + ".gold.json"))["target"]},
        )
        r = {
            "stage": stage,
            "before_turn": t,
            "prior_turns": b["turns"],
            "prior_operations": b["used"],
            "request_sha256": b["request_sha256"],
            "prefix_sha256": digest(b["wire"]),
            "seen_count": len(b["seen"]),
            "fixed_response_sha256": digest(b["fixed"]) if b["fixed"] else None,
        }
        if case in LEARN:
            bundle = packet(case)
            immutable(FD / "cases" / (case + ".packet.json"), bundle)
            r.update(
                packet_sha256=digest(bundle), packet_events=len(bundle["trajectory"])
            )
        records[case] = r
    immutable(P / "history.lock.json", records)
    return records


if __name__ == "__main__":
    setup()
