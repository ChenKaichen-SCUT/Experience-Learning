"""Authenticate request histories against the actual provider, search and local page receipts."""

import json
from dataclasses import dataclass, field
from functools import lru_cache

from common import read, sha
from fd3_run import CLOSE, wire_messages
from fd4_tools import page_of, reader
from fd5_control import rows
from fd5_http import payload, search_schema
from fd5_paths import FD
from fd5_retrieve import docs_from, visible_docs
from fd5_run import READ, experience
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from search_ttl.agent.prompts import render_system_prompt, render_user_prompt

BUDGET = "(search budget exhausted; please answer with what you have.)"
NUDGE = (
    "You produced no visible output and made no tool call. Either call `search` with a new query, or commit to "
    "your final answer in this exact format as your visible message text:\n\nExplanation: ...\nExact Answer: ...\nConfidence: 0–100%"
)


@dataclass
class Boundary:
    wire: list
    turns: int = 0
    used: int = 0
    searches: int = 0
    reads: int = 0
    seen: set = field(default_factory=set)
    last_search_id: str | None = None


def decode(wire):
    out = []
    for m in wire:
        role = m["role"]
        if role == "assistant":
            calls = [
                {
                    "name": c["function"]["name"],
                    "args": json.loads(c["function"]["arguments"]),
                    "id": c["id"],
                    "type": "tool_call",
                }
                for c in m.get("tool_calls") or []
            ]
            out.append(
                AIMessage(
                    content=m.get("content") or "",
                    tool_calls=calls,
                    additional_kwargs={
                        "fd2_original_assistant": m,
                        "reasoning_content": m.get("reasoning_content") or "",
                    },
                )
            )
        elif role == "tool":
            out.append(
                ToolMessage(content=m["content"], tool_call_id=m["tool_call_id"])
            )
        elif role in ("system", "user"):
            out.append(
                (SystemMessage if role == "system" else HumanMessage)(
                    content=m["content"]
                )
            )
        else:
            raise ValueError("Unexpected wire role")
    if wire_messages(out) != wire:
        raise ValueError("Lossy message conversion")
    return out


@lru_cache(maxsize=128)
def verified_page(did, page):
    corpus, tok = reader()
    return page_of(corpus.get(did), tok, page)


def check_operation(e, receipt, row, call, batch_seen, verify_pages):
    assert sha(call["id"].encode()) == e["call_sha256"] == row["call_sha256"]
    args = json.loads(call["function"]["arguments"])
    name = call["function"]["name"]
    assert (
        row["kind"]
        == e["kind"]
        == {"search": "search", "read_document": "read"}.get(name, "invalid")
    )
    assert (
        sha(receipt["tool_str"].encode())
        == e["visible_sha256"]
        == row["visible_sha256"]
    )
    assert (
        e["turn"] == row["turn"]
        and e["step"] == row["step"]
        and e["status"] == row["status"]
    )
    if "docs" in receipt:
        assert (
            args == {"query": receipt["query"]}
            and sha(receipt["query"].encode()) == row["query_sha256"]
        )
        assert (
            receipt["docs"]
            == visible_docs(receipt["tool_str"])
            == docs_from(receipt["wire"])
        )
        assert row["windows"] == [sha(d["snippet"].encode()) for d in receipt["docs"]]
    else:
        assert (
            receipt["arguments"] == args
            and json.loads(receipt["tool_str"]) == receipt["result"]
        )
        if name == "read_document":
            assert row["seen"] == (args.get("docid") in batch_seen)
        result = receipt["result"]
        if "text" in result:
            assert (
                name == "read_document"
                and args["docid"] in batch_seen
                and row["page"] == args.get("page", 0)
            )
            assert sha(result["text"].encode()) == row["content_sha256"]
            if verify_pages:
                part, more, chars, tokens, n = verified_page(
                    args["docid"], args.get("page", 0)
                )
                assert (part, more, chars, tokens, n) == (
                    result["text"],
                    result["has_more"],
                    row["char_range"],
                    row["source_token_range"],
                    row["page_tokens"],
                )
    return receipt["tool_str"]


def replay(case, arm, stop_before=None, verify_pages=True, base=None, ledger=None):
    """Return a boundary only from a captured request. Historical reads use the seen set when the model chose them."""
    rid = case + "-" + arm
    run = read(FD / "runs" / (rid + ".trajectory.json"))
    ledger = {r["id"]: r for r in rows()} if ledger is None else ledger
    by_turn = {}
    for e in run["tools"]:
        by_turn.setdefault(e["turn"], []).append(e)
    system = {"role": "system", "content": render_system_prompt(experience(arm))}
    q = read(FD / "runs" / (case + ".input.json"))["question"]
    state = (
        Boundary(
            [system, {"role": "user", "content": render_user_prompt(q, template="bcp")}]
        )
        if base is None
        else Boundary(
            [system, *base.wire[1:]],
            seen=set(base.seen),
            turns=base.turns,
            used=base.used,
            searches=base.searches,
            reads=base.reads,
            last_search_id=base.last_search_id,
        )
    )
    schema = [search_schema()] + ([] if arm == "A" else [READ])
    denials = {(i["turn"], i["id_sha256"]) for i in run["unexecuted_after_cap"]}
    for turn in range(1, run["turns"] + 1):
        ident = rid + f"-t{turn:02d}"
        req = FD / "http" / (ident + ".request.json")
        if not req.exists():
            assert run["status"] == "infrastructure_error" and ident not in ledger
            break
        assert sha(req.read_bytes()) == ledger[ident]["request_sha256"]
        assert read(req) == payload(state.wire, schema)
        if turn == stop_before:
            if (
                state.wire[-1]["role"] != "tool"
                or state.used >= 50
                or state.turns >= 50
            ):
                raise ValueError("Ineligible historical boundary")
            return state
        response = FD / "http" / (ident + ".response.json")
        if not response.exists() or ledger[ident]["status"] != "ok":
            break
        assert sha(response.read_bytes()) == ledger[ident]["private_response_sha256"]
        choice = read(response)["choices"][0]
        if choice["finish_reason"] == "length":
            break
        msg = {
            k: v
            for k, v in choice["message"].items()
            if k in ("role", "content", "reasoning_content", "tool_calls")
        }
        state.wire.append(msg)
        state.turns += 1
        calls = msg.get("tool_calls") or []
        batch_seen = set(state.seen)
        entries = iter(by_turn.get(turn, []))
        if len({c["id"] for c in calls}) != len(calls):
            raise ValueError("Overlapping IDs within batch")
        for call in calls:
            key = sha(call["id"].encode())
            if (turn, key) in denials:
                message = BUDGET
            else:
                e = next(entries, None)
                if e is None:
                    assert turn == run["turns"] and run["status"] in (
                        "completed",
                        "infrastructure_error",
                        "truncated",
                    )
                    break
                receipt = read(FD / "retrievals" / (e["id"] + ".json"))
                row = ledger[e["id"]]
                message = check_operation(
                    e, receipt, row, call, batch_seen, verify_pages
                )
                state.used += 1
                if "docs" in receipt:
                    state.last_search_id = call["id"]
                    state.searches += 1
                    state.seen.update(str(d["docid"]) for d in receipt["docs"])
                if row["kind"] == "read" and row.get("error_type") not in (
                    "unavailable_tool",
                    "reading_allowance_exhausted",
                ):
                    state.reads += 1
            state.wire.append(
                {"role": "tool", "tool_call_id": call["id"], "content": message}
            )
        assert next(entries, None) is None
        if not calls and not msg.get("content") and turn < run["turns"]:
            state.wire.append({"role": "user", "content": NUDGE})
    if stop_before is not None:
        raise ValueError("Requested boundary absent")
    close = FD / "http" / (rid + "-close.request.json")
    if close.exists():
        assert sha(close.read_bytes()) == ledger[rid + "-close"]["request_sha256"]
        assert read(close) == payload(state.wire + [{"role": "user", "content": CLOSE}])
    return state
