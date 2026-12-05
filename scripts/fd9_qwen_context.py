"""Deterministic physical-window projection of ordinary, branch-local tool history."""

import copy
import json

from fd9_qwen_common import digest, sha
from fd9_qwen_model import Capacity

PREFIX = 96


def visible_parts(content):
    from fd5_retrieve import visible_docs

    try:
        data = json.loads(content)
    except ValueError:
        data = None
    if isinstance(data, dict) and "docid" in data and "text" in data:
        return [("page", data["docid"], data["page"], data["text"])]
    try:
        docs = visible_docs(content)
        if all(isinstance(d, dict) and "docid" in d and "snippet" in d for d in docs):
            return [
                ("rank", d["docid"], i, d["snippet"]) for i, d in enumerate(docs, 1)
            ]
    except (TypeError, ValueError):
        pass
    return []


def compact(message, call):
    original = message["content"]
    parts = visible_parts(original)
    if not parts:
        return original, []
    summaries = []
    ranges = []
    for k, doc, v, t in parts:
        kept = t[:PREFIX]
        summaries.append({"docid": str(doc), k: v, "verbatim_prefix": kept})
        ranges.append(
            {
                "doc_sha256": digest(str(doc)),
                "kind": k,
                "position": v,
                "original_chars": len(t),
                "kept_chars": len(kept),
                "removed_char_range": [len(kept), len(t)],
                "segment_sha256": sha(t.encode()),
                "prefix_sha256": sha(kept.encode()),
            }
        )
    x = {
        "history_projection": "Earlier tool response, showing original document positions and verbatim prefixes only.",
        "tool": call["function"]["name"],
        "arguments": json.loads(call["function"]["arguments"]),
        "items": summaries,
    }
    new = json.dumps(x, ensure_ascii=False, separators=(",", ":"))
    if len(new.encode()) >= len(original.encode()):
        return original, []
    return new, ranges


def project(backend, raw, tools=None, minimum=2048):
    if any("reasoning_content" in m or "reasoning" in m for m in raw):
        raise ValueError("Private thoughts in ordinary history")
    msgs = copy.deepcopy(raw)
    original = backend.count(msgs, tools)
    n = original
    audit = {
        "policy": "ordinary-history-v1",
        "original_sha256": digest(raw),
        "original_tokens": n,
        "minimum_generation_space": minimum,
        "changes": [],
    }
    calls = {}
    groups = []
    replied = set()
    for i, m in enumerate(msgs):
        if m["role"] == "assistant" and m.get("tool_calls"):
            groups.append((i, []))
            for call in m["tool_calls"]:
                if call["id"] in calls:
                    raise ValueError("Duplicate call ID across branch history")
                calls[call["id"]] = call
        if m["role"] == "tool":
            if not groups or m["tool_call_id"] not in {
                c["id"] for c in msgs[groups[-1][0]]["tool_calls"]
            }:
                raise ValueError("Unpaired tool receipt")
            if m["tool_call_id"] in replied:
                raise ValueError("Repeated tool reply ID")
            replied.add(m["tool_call_id"])
            groups[-1][1].append(i)
    if sum(len(z[1]) for z in groups) != len(calls):
        raise ValueError("Missing or repeated tool reply in history")

    def log(i, old, new, spans):
        msgs[i]["content"] = new
        audit["changes"].append(
            {
                "message": i,
                "call": digest(msgs[i].get("tool_call_id", "")),
                "before_sha256": sha(old.encode()),
                "after_sha256": sha(new.encode()),
                "before_bytes": len(old.encode()),
                "after_bytes": len(new.encode()),
                "source_ranges": spans,
            }
        )

    for _, indices in groups[:-1]:
        if n + minimum + 1 <= backend.context:
            break
        for i in indices:
            m = msgs[i]
            new, spans = compact(m, calls[m["tool_call_id"]])
            if spans:
                log(i, m["content"], new, spans)
        n = backend.count(msgs, tools)
    for i, _ in groups[:-1]:
        if n + minimum + 1 <= backend.context:
            break
        old = msgs[i].get("content") or ""
        if len(old) > PREFIX * 2:
            log(
                i,
                old,
                old[:PREFIX] + " [earlier ordinary text shortened]",
                [{"original_chars": len(old), "kept_chars": PREFIX}],
            )
            n = backend.count(msgs, tools)
    audit.update(
        projected_sha256=digest(msgs),
        actual_tokens=n,
        remaining_space=backend.context - n - 1,
        applied=bool(audit["changes"]),
    )
    if n + minimum + 1 > backend.context:
        err = Capacity(
            "Most recent intact batch and fixed material exceed the physical slot"
        )
        err.audit = audit
        raise err
    return msgs, audit
