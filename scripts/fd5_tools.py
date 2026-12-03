"""Count proposed operations independently of successful searches or pages returned."""

import json
import time

from common import read, sha
from fd3_inspect import doc_key
from fd4_tools import READ, page_of, reader
from fd5_control import reserve, rows, settle
from fd5_http import save
from fd5_paths import FD
from fd5_retrieve import fetch

__all__ = ["READ", "ArmTools"]


class ArmTools:
    def __init__(self, case, arm, mcp, limit=50, read_limit=8, prior=()):
        self.case, self.arm, self.mcp = case, arm, mcp
        self.limit, self.read_limit = limit, read_limit
        self.allow_read = arm in (
            "B",
            "C",
            "LB",
            "LK",
            "LC",
            "L2B",
            "L2K",
            "L2C",
            "L1B",
            "L1K",
            "L1C",
        )
        self.seen = set(map(str, prior))
        self.used = self.search_attempts = self.read_attempts = self.denied_reads = 0
        self.searches = self.pages = 0
        self.events = []

    async def execute(self, name, args, turn, call_id, seen_at_generation):
        if self.used >= self.limit:
            raise ValueError("No total allowance")
        self.used += 1
        step = self.used
        ident = f"{self.case}-{self.arm}-u{step:02d}"
        kind = {"read_document": "read", "search": "search"}.get(name, "invalid")
        file = FD / "retrievals" / (ident + ".json")
        meta = {
            "case": self.case,
            "arm": self.arm,
            "turn": turn,
            "step": step,
            "call_sha256": sha(call_id.encode()),
        }
        error = None
        query = args.get("query") if isinstance(args, dict) else None
        did = args.get("docid") if isinstance(args, dict) else None
        page = args.get("page", 0) if isinstance(args, dict) else None
        if kind == "search":
            self.search_attempts += 1
            if not isinstance(query, str) or not query.strip():
                error = "missing_search_query"
        elif kind == "read":
            if not self.allow_read:
                error = "unavailable_tool"
            elif self.read_attempts >= self.read_limit:
                error = "reading_allowance_exhausted"
            if error:
                self.denied_reads += 1
            else:
                self.read_attempts += 1
            allowed = isinstance(did, str) and did in seen_at_generation
            meta.update(
                doc=doc_key(did), seen=allowed, page=page if type(page) is int else None
            )
            if not error and not allowed:
                error = "unseen_document"
        else:
            error = "unavailable_tool"
        if file.exists():
            record = read(file)
            orig = next(r for r in rows() if r["id"] == ident)
            expected = (
                {"query": record["query"]} if "query" in record else record["arguments"]
            )
            if (
                orig["call_sha256"] != meta["call_sha256"]
                or orig["kind"] != kind
                or orig["status"] not in ("ok", "tool_error")
                or args != expected
                or sha(record["tool_str"].encode()) != orig["visible_sha256"]
            ):
                raise RuntimeError("Inconsistent replay in this logical step")
        elif kind == "search" and not error:
            record = await fetch(self.mcp, ident, query, "actor", **meta)
        else:
            reserve(ident, kind, dict(purpose="actor", **meta))
            start = time.monotonic()
            page_meta = {}
            result = {"docid": did, "page": page} if kind == "read" else {}
            try:
                if error:
                    raise ValueError(error)
                corpus, tok = reader()
                part, more, chars, tokens, n = page_of(corpus.get(did), tok, page)
                result.update(text=part, has_more=more)
                page_meta = {
                    "content_sha256": sha(part.encode()),
                    "char_range": chars,
                    "source_token_range": tokens,
                    "page_tokens": n,
                    "has_more": more,
                }
            except ValueError as exc:
                result["error"] = str(exc)
            except Exception as exc:
                settle(
                    ident,
                    status="error",
                    error_type=type(exc).__name__,
                    known_cost_usd=0,
                )
                raise
            wire = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
            record = dict(arguments=args, result=result, tool_str=wire, **page_meta)
            save(file, record)
            settle(
                ident,
                status="tool_error" if "error" in result else "ok",
                error_type=result.get("error"),
                known_cost_usd=0,
                visible_sha256=sha(wire.encode()),
                latency_seconds=round(time.monotonic() - start, 3),
                **page_meta,
            )
        if "docs" in record:
            self.seen.update(str(d["docid"]) for d in record["docs"])
            self.searches += 1
        elif "text" in record.get("result", {}):
            self.pages += 1
        self.events.append(
            {
                "id": ident,
                "step": step,
                "kind": kind,
                "turn": turn,
                "call_sha256": meta["call_sha256"],
                "status": "tool_error" if "error" in record.get("result", {}) else "ok",
                "visible_sha256": sha(record["tool_str"].encode()),
            }
        )
        return record["tool_str"]
