"""Verify host-only originals, then issue separate actor, learner and reviewer projections."""

import json
import sqlite3
from contextlib import closing
from functools import lru_cache
from common import ROOT, read, sha
from fd6_cases import boundary as historical_boundary, packet as historical_packet
from fd6_runner import PYTHON, search_schema, render_system_prompt, render_user_prompt
from fd4_tools import READ
from fd7_paths import FD, HIST, MANUAL, PRIOR, digest, immutable


@lru_cache
def ledger6():
    uri = (PRIOR / "system/ledger.sqlite").as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        return {
            r["id"]: r
            for (s,) in db.execute("SELECT value FROM records")
            for r in [json.loads(s)]
        }


def wire6(ident, kind):
    p = PRIOR / "http" / (ident + "." + kind + ".json")
    row = ledger6()[ident]
    assert row["status"] == "ok" and sha(p.read_bytes()) == row[kind + "_sha256"]
    return read(p)


def sixth_boundary(case):
    arm = "P" if case == "N02" else "O"
    rid = f"new-{case}-{arm}"
    r = read(PRIOR / "runs" / (rid + ".json"))
    g = read(PRIOR / "scoring" / (rid + ".verified.json"))
    assert g["trajectory_sha256"] == digest(r)
    if case == "N01":
        audit = [
            json.loads(s)
            for s in (ROOT / "reports/fd6/new_cross_arm_visibility.jsonl")
            .read_bytes()
            .splitlines()
        ]
        docs = {
            x["doc_sha256"]
            for x in audit
            if x["case"] == "N01" and "B" in x["donor_arms"]
        }
        assert len(docs) == 1
        turn = (
            next(
                o["turn"]
                for o in r["ops"]
                if o["name"] == "search"
                and any(
                    digest(str(d["docid"])) in docs
                    for d in read(PRIOR / "receipts" / (o["id"] + ".json"))["docs"]
                )
            )
            + 1
        )
    else:
        turn = r["decisions"][-1]["turn"]
        assert r["status"] == "unknown" and g["compatibility"] is True
    seen = set()
    refs = {}
    used = searches = 0
    last = None
    prior = None
    for d in r["decisions"]:
        ident = d["id"]
        req = wire6(ident, "request")
        response = wire6(ident, "response")
        wire = req["messages"]
        choice = response["choices"][0]
        m = choice["message"]
        assert digest(wire) == d["prefix"] and digest(response) == d["response"]
        if prior is not None:
            assert wire[: len(prior)] == prior and all(
                x["role"] == "user" for x in wire[len(prior) :]
            )
        assert req["tools"] == (
            [search_schema(), PYTHON] if arm == "P" else [search_schema()]
        )
        if d["turn"] == turn:
            assert wire[-1]["role"] == "tool"
            if case == "N02":
                assert len(m["tool_calls"]) == 1 and not m.get("content") and used == 35
            return {
                "wire": wire,
                "turns": turn - 1,
                "used": used,
                "seen": sorted(seen),
                "last": last,
                "searches": searches,
                "schemas": req["tools"],
                "fixed": response if case == "N02" else None,
                "request_sha256": ledger6()[ident]["request_sha256"],
                "prefix_receipts": refs,
            }
        prior = [
            *wire,
            {
                k: v
                for k, v in m.items()
                if k in ("role", "content", "reasoning_content", "tool_calls")
            },
        ]
        ops = [x for x in r["ops"] if x["turn"] == d["turn"]]
        calls = m.get("tool_calls") or []
        assert len(calls) == len(ops)
        for o, c in zip(ops, calls):
            rec = read(PRIOR / "receipts" / (o["id"] + ".json"))
            args = json.loads(c["function"]["arguments"])
            assert (
                digest(rec) == o["receipt_sha256"]
                and sha(rec["text"].encode()) == o["visible_sha256"]
            )
            assert (
                rec["request"]["call_id"] == c["id"]
                and rec["request"]["args"] == args
                and o["name"] == c["function"]["name"]
            )
            used += 1
            refs[str(used)] = {
                k: o[k] for k in ("id", "name", "implementation", "receipt_sha256")
            }
            if o["name"] == "search" and rec["ok"]:
                searches += 1
                last = c["id"]
                seen.update(str(x["docid"]) for x in rec["docs"])
            prior.append(
                {"role": "tool", "tool_call_id": c["id"], "content": rec["text"]}
            )
    raise ValueError("Authenticated decision not found")


def sources():
    lock = read(ROOT / "protocol/fd6/history.lock.json")
    pub = {}
    for c in HIST:
        b = sixth_boundary(c) if c.startswith("N") else historical_boundary(c)
        if c in lock:
            assert (
                b["request_sha256"] == lock[c]["request_sha256"]
                and digest(b["wire"]) == lock[c]["prefix_sha256"]
            )
            assert (digest(b["fixed"]) if b["fixed"] else None) == lock[c][
                "fixed_response_sha256"
            ]
        immutable(FD / "cases" / (c + ".boundary.json"), b)
        for sub, suf in [("cases", "input"), ("scoring", "gold")]:
            name = c + "." + suf + ".json"
            immutable(FD / sub / name, read(PRIOR / sub / name))
        p = {}
        if c in ("F04", "T07"):
            pk = historical_packet(c)
            assert digest(pk) == lock[c]["packet_sha256"]
            pk["case_alias"] = "source-" + digest(["fd7", c])[:10]
            if c == "F04":
                choice = b["fixed"]["choices"][0]
                from search_ttl.agent.search_agent import _looks_like_final_answer

                pk["observable_runtime_events"].update(
                    ordinary_visible_final=False,
                    final_event=pk["trajectory"][-1]["event"],
                    last_normal_content_present=bool(choice["message"].get("content")),
                    pending_requests=len(choice["message"]["tool_calls"]),
                    matching_returns=len(pk["trajectory"][-1]["tool_responses"]),
                    private_field_has_final_format=bool(
                        _looks_like_final_answer(
                            choice["message"].get("reasoning_content") or ""
                        )
                    ),
                )
            immutable(FD / "cases" / (c + ".packet.json"), pk)
            p = {"learner_packet_sha256": digest(pk)}
        pub[c] = {
            "prefix_sha256": digest(b["wire"]),
            "request_sha256": b["request_sha256"],
            "response_sha256": digest(b["fixed"]) if b["fixed"] else None,
            "schemas_sha256": digest(b["schemas"]),
            "prior_turns": b["turns"],
            "prior_operations": b["used"],
            "seen": len(b["seen"]),
            "pending": len(b["fixed"]["choices"][0]["message"].get("tool_calls") or [])
            if b["fixed"]
            else 0,
            **p,
        }
    return pub


def get_input(c):
    if c == "F04F":
        c = "F04"
    return read(FD / "cases" / (c + ".input.json"))["question"]


def begin(c):
    if c == "F04F":
        return {**begin("F04"), "fixed": None}
    if c in HIST:
        return read(FD / "cases" / (c + ".boundary.json"))
    return {
        "wire": [
            {
                "role": "system",
                "content": render_system_prompt(MANUAL.read_text(encoding="utf8")),
            },
            {
                "role": "user",
                "content": render_user_prompt(get_input(c), template="bcp"),
            },
        ],
        "schemas": [search_schema(), READ],
        "used": 0,
        "turns": 0,
        "seen": [],
        "last": None,
        "searches": 0,
        "fixed": None,
    }


def learner_packet(case):
    if case not in ("F04", "T07"):
        raise ValueError("Unavailable learning source")
    return read(FD / "cases" / (case + ".packet.json"))
