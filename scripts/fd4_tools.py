"""Genuine retrieval and arm-local, sequential access to already retrieved source documents."""

import json
import time
from functools import lru_cache

from common import sha
from fd2_store import Corpus
from fd3_inspect import doc_key
from fd4_control import reserve, settle
from fd4_http import save
from fd4_paths import FD, OLD
from fd4_retrieve import fetch, visible_docs

READ = {
    "type": "function",
    "function": {
        "name": "read_document",
        "description": "Read a page of the original text of a document already returned by search. Use page 0 for the first page, and later pages when needed.",
        "parameters": {
            "type": "object",
            "properties": {
                "docid": {"type": "string"},
                "page": {"type": "integer", "default": 0, "minimum": 0},
            },
            "required": ["docid"],
        },
    },
}


@lru_cache(maxsize=1)
def reader():
    from transformers import AutoTokenizer

    tok = AutoTokenizer.from_pretrained(
        str(OLD / "data/tokenizer"), local_files_only=True
    )
    return Corpus(OLD / "data/corpus/data"), tok


def page_of(text, tokenizer, page, size=4096):
    """Preserve source characters, including navigation and multi-token Unicode code points."""
    if not text:
        raise ValueError("empty_document")
    if type(page) is not int or page < 0:
        raise ValueError("page_out_of_range")
    offsets = tokenizer(
        text, add_special_tokens=False, return_offsets_mapping=True, verbose=False
    )["offset_mapping"]
    lo = begin = number = 0
    while lo < len(offsets):
        hi = min(len(offsets), lo + size)
        while hi < len(offsets) and hi > lo and offsets[hi][0] < offsets[hi - 1][1]:
            hi -= 1
        if hi == lo:
            raise ValueError("unsplittable_character")
        end = len(text) if hi == len(offsets) else offsets[hi][0]
        part = text[begin:end]
        actual = len(tokenizer.encode(part, add_special_tokens=False, verbose=False))
        while actual > size and hi > lo + 1:
            hi -= 1
            while hi > lo and offsets[hi][0] < offsets[hi - 1][1]:
                hi -= 1
            end = offsets[hi][0]
            part = text[begin:end]
            actual = len(
                tokenizer.encode(part, add_special_tokens=False, verbose=False)
            )
        if actual > size or hi <= lo:
            raise ValueError("unsafe_page_boundary")
        if number == page:
            return part, hi < len(offsets), [begin, end], [lo, hi], actual
        number += 1
        begin, lo = end, hi
    raise ValueError("page_out_of_range")


def ranked_prefix_document(wire):
    ranks = {}
    for msg in wire:
        if msg["role"] == "tool":
            for rank, d in enumerate(visible_docs(msg["content"]), 1):
                ranks.setdefault(str(d["docid"]), []).append(rank)
    return min(ranks, key=lambda k: (-len(ranks[k]), sum(ranks[k]) / len(ranks[k])))


def controller_message(name, args, text):
    return (
        "The controller executed one "
        + name
        + " at this boundary. Arguments: "
        + json.dumps(args, ensure_ascii=False)
        + "\nResults:\n"
        + text
        + "\nContinue solving the original question using this observation and your existing tools."
    )


class ArmTools:
    def __init__(self, case, arm, client, prior_docs, limit):
        self.case, self.arm, self.client = case, arm, client
        self.prefix_docs = frozenset(map(str, prior_docs))
        self.seen = set(self.prefix_docs)
        self.limit = limit
        self.searches = self.reads = 0
        self.events = []

    @property
    def used(self):
        return self.searches + self.reads

    async def execute(self, name, args, turn, controller=False):
        if self.used >= self.limit:
            raise ValueError("tool_budget_exhausted")
        purpose = "controller" if controller else "actor"
        meta = {"case": self.case, "arm": self.arm, "turn": turn}
        stem = self.case + "-" + self.arm
        if name == "search":
            self.searches += 1
            ident = f"{stem}-s{self.searches:02d}"
            record = await fetch(self.client, ident, args["query"], purpose, **meta)
            self.seen.update(str(d["docid"]) for d in record["docs"])
            self.events.append(
                {
                    "id": ident,
                    "name": name,
                    "purpose": purpose,
                    "turn": turn,
                    "visible_sha256": sha(record["tool_str"].encode()),
                }
            )
            return record["tool_str"]
        if name != "read_document" or self.arm not in ("R", "P"):
            return "Unknown tool."
        if self.reads >= 2:
            return "The reading allowance is exhausted."
        self.reads += 1
        ident = f"{stem}-r{self.reads:02d}"
        did, page = args.get("docid"), args.get("page", 0)
        ok = isinstance(did, str) and did in self.seen
        meta.update(
            page=page if type(page) is int else None,
            seen=ok,
            prefix_seen=isinstance(did, str) and did in self.prefix_docs,
            doc=doc_key(did),
            purpose=purpose,
        )
        reserve(ident, "read", meta)
        start = time.monotonic()
        result = {"docid": did, "page": page}
        info = {}
        try:
            if not ok:
                raise ValueError("unseen_document")
            corpus, tok = reader()
            part, more, chars, tokens, n = page_of(corpus.get(did), tok, page)
            result.update(text=part, has_more=more)
            info.update(
                content_sha256=sha(part.encode()),
                char_range=chars,
                source_token_range=tokens,
                page_tokens=n,
                has_more=more,
            )
        except ValueError as exc:
            result["error"] = str(exc)
        except Exception as exc:
            settle(
                ident, status="error", error_type=type(exc).__name__, known_cost_usd=0
            )
            raise
        wire = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
        save(
            FD / "retrievals" / (ident + ".json"),
            {"arguments": args, "result": result, "tool_str": wire, **info},
        )
        settle(
            ident,
            status="error" if "error" in result else "ok",
            known_cost_usd=0,
            error_type=result.get("error"),
            visible_sha256=sha(wire.encode()),
            latency_seconds=round(time.monotonic() - start, 3),
            **info,
        )
        self.events.append(
            {
                "name": name,
                "id": ident,
                "turn": turn,
                "purpose": purpose,
                "visible_sha256": sha(wire.encode()),
            }
        )
        return wire
