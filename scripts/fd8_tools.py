"""Execute the exact frozen tool. Each independent menu has exactly one reader."""

import asyncio
import json
import re
import threading
import time
from types import SimpleNamespace

from fd4_tools import READ
from fd6_sandbox import execute
from fd8_common import digest, norm, tool, wire

reader_lock = threading.RLock()


def unbox(text):
    try:
        value = json.loads(text)
        return (
            value.get("result", value.get("text", value))
            if isinstance(value, dict)
            else value
        )
    except (ValueError, TypeError):
        return text


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for x in value:
            yield from strings(x)
    elif isinstance(value, dict):
        for x in value.values():
            yield from strings(x)


def covers(text, span, *, serialized=False):
    if serialized:
        forms = [
            span,
            json.dumps(span, ensure_ascii=False)[1:-1],
            json.dumps(" ".join(span.split()), ensure_ascii=False)[1:-1],
        ]
        return any(norm(x) in norm(text) for x in forms)
    return any(norm(span) in norm(s) for s in strings(unbox(text)))


def cut_tokens(text, n, tok):
    offsets = tok(
        text, add_special_tokens=False, return_offsets_mapping=True, verbose=False
    )["offset_mapping"]
    if len(offsets) <= n:
        return text, len(offsets)
    end = n
    while end and offsets[end][0] < offsets[end - 1][1]:
        end -= 1
    value = text[: offsets[end][0]]
    while value and len(tok.encode(value, add_special_tokens=False, verbose=False)) > n:
        value = value[:-1]
    return value, len(offsets)


def invoke(ident, arm, args, seen, getter):
    from fd7_contracts import argument_error
    from fd7_runner import Run

    start = time.monotonic()
    if arm == "H":
        # Call the pinned reference branch, including its original error and serialization behavior.
        r = SimpleNamespace(
            id="offH-" + ident,
            base={"schemas": []},
            schemas=[READ],
            arm="H",
            assets={},
            used=0,
            turn=1,
            meta={"phase": "offline"},
            ops=[],
        )
        with reader_lock:
            rec = asyncio.run(
                Run.operate(r, READ["function"]["name"], args, ident, frozenset(seen))
            )
    else:
        code, schema, _ = tool(arm)
        problem = argument_error(
            schema["name"], args, [{"type": "function", "function": schema}]
        )
        if problem:
            rec = {
                "text": json.dumps({"error": problem}, ensure_ascii=False),
                "ok": False,
            }
        else:
            w = execute(code, args, set(seen), getter)
            native = {k: v for k, v in w.items() if k in ("result", "error")}
            rec = {
                "text": wire(native),
                "ok": "error" not in native,
                "accesses": w["accesses"],
                "ranges": w["ranges"],
                "code_sha256": digest(code),
            }
    return {**rec, "elapsed": time.monotonic() - start}


def blind_args(arm, did, terms, previous, *, chunks=False):
    base = {"docid": did}
    if arm == "H":
        page = len(previous)
        if page and not json.loads(previous[-1]["text"]).get("has_more"):
            return None
        return {**base, "page": page}
    if arm == "G-R":
        if not chunks and not previous:
            return base
        if (
            not chunks
            and previous
            and previous[0]["ok"]
            and isinstance(unbox(previous[0]["text"]), str)
            and not unbox(previous[0]["text"]).startswith("ERROR:")
        ):
            return None
        index = len(previous) if chunks else len(previous) - 1
        if index > 0 and len(str(unbox(previous[-1]["text"]))) < 12000:
            return None
        return {**base, "start": max(0, index) * 12000, "length": 12000}
    if arm == "G-B":
        seq = (
            [{"pattern": re.escape(t)} for t in terms[:2]]
            + ([{"pattern": "|".join(map(re.escape, terms))}] if terms else [])
            + [{}]
        )
    elif arm == "G-D":
        seq = [{"terms": [t]} for t in terms[:2]] + [
            {"terms": terms},
            {"terms": terms, "window": 360},
        ]
    elif arm == "6-inspect":
        seq = [{"query": t} for t in terms] + (
            [{"query": terms[0], "context_lines": 3}] if terms else []
        )
    elif arm == "6-read":
        seq = (
            [{"query": t} for t in terms[:2]]
            + ([{"query": " ".join(terms)}] if terms else [])
            + [{}]
        )
    else:
        seq = [{"keyword": t} for t in terms] + [{}]
    past = {digest(v["args"]) for v in previous}
    return next(({**base, **z} for z in seq if digest({**base, **z}) not in past), None)
