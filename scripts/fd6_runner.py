"""Resume the deployed upstream loop. Only approved pure router decisions can change its control."""

import asyncio
import json
import sys
import time
import types
from functools import lru_cache

from common import read, sha
from fd6_paths import (
    FD,
    HIST,
    MANUAL,
    SOURCE,
    P,
    configure_env,
    digest,
    immutable,
    live,
    utc,
)

configure_env()
from fd3_run import SearchAgent, SearchAgentConfig, finish_messages, wire_messages
from fd4_tools import READ, page_of, reader
from fd5_http import search_schema
from fd5_wire import BUDGET, decode
from fd6_control import TransportUnknown, call, payload
from fd6_sandbox import execute
from fd6_search import client, retrieve
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from search_ttl.agent.prompts import render_system_prompt, render_user_prompt
from search_ttl.agent.search_agent import _looks_like_final_answer

EMPTY = {"experience": [], "edits": [], "tools": {}, "workflow": None}
PYTHON = {
    "type": "function",
    "function": {
        "name": "run_python",
        "description": "Execute transient Python 3.11. Define run(args,get_seen_document) and return JSON-serializable output. get_seen_document(docid) returns text only for documents previously returned to this task. No files, network, subprocesses or persistence; pure Python standard library.",
        "parameters": {
            "type": "object",
            "properties": {"code": {"type": "string"}, "arguments": {"type": "object"}},
            "required": ["code", "arguments"],
        },
    },
}


def tool_schema(tool):
    return {
        "type": "function",
        "function": {k: tool[k] for k in ("name", "description", "parameters")},
    }


def experience(base, assets):
    base = "\n\n".join(x for x in [base, *assets["experience"]] if x)
    for pair in assets["edits"]:
        if pair["old"] in base:
            base = base.replace(pair["old"], pair["new"], 1)
    return base


def schema_for(base, arm, assets):
    menus = list(base)
    if arm == "P":
        menus.append(PYTHON)
    if arm == "H" and READ not in menus:
        menus.append(READ)
    inherited = {m["function"]["name"] for m in menus}
    menus.extend(
        tool_schema(t) for t in assets["tools"].values() if t["name"] not in inherited
    )
    names = [x["function"]["name"] for x in menus]
    if len(set(names)) != len(names):
        raise ValueError("Overlapping menu")
    return menus


def ai_message(msg):
    calls = [
        {
            "name": c["function"]["name"],
            "args": json.loads(c["function"]["arguments"]),
            "id": c["id"],
            "type": "tool_call",
        }
        for c in msg.get("tool_calls") or []
    ]
    return AIMessage(
        content=msg.get("content") or "",
        tool_calls=calls,
        additional_kwargs={
            "fd2_original_assistant": msg,
            "reasoning_content": msg.get("reasoning_content") or "",
        },
    )


def ordinary_terminal(msg, upstream):
    text = msg.get("content") or ""
    if msg.get("tool_calls"):
        return "unknown", ""
    if text.strip() and text.strip() == (upstream or "").strip():
        return "completed", text
    if not text.strip() and not upstream:
        return "abstention", ""
    return "unknown", ""


@lru_cache
def loop(routed):
    if (
        sha(SOURCE.read_bytes())
        != read(P / "sources.lock.json")["deployed_search_agent_sha256"]
    ):
        raise RuntimeError("Deployed FINDER loop differs from the initial lock")
    source = SOURCE.read_text(encoding="utf8")
    start = '        while state.status == "running":'
    assert source.count(start) == 1
    source = source.replace(start, "        self.restore(state)\n" + start)
    if routed:
        marker = '            if text_content:\n                state.steps.append({"type": "output_text"'
        assert source.count(marker) == 1
        source = source.replace(
            marker,
            "            if await self.route(state,text_content,tool_calls):\n                continue\n\n"
            + marker,
        )
    name = "search_ttl.agent._fd6_" + str(routed)
    mod = types.ModuleType(name)
    mod.__package__ = "search_ttl.agent"
    sys.modules[name] = mod
    # Only the pinned deployed source enters this synchronous loader. Candidate code runs in Docker.
    exec(compile(source, str(SOURCE) + "[fd6]", "exec"), mod.__dict__)  # noqa: S102
    return mod.SearchAgent.arun


def get_input(case):
    return read(FD / "cases" / (case + ".input.json"))["question"]


def begin(case):
    if case in HIST:
        return read(FD / "cases" / (case + ".boundary.json"))
    q = get_input(case)
    manual = MANUAL.read_text(encoding="utf8")
    return {
        "wire": [
            {"role": "system", "content": render_system_prompt(manual)},
            {"role": "user", "content": render_user_prompt(q, template="bcp")},
        ],
        "schemas": [search_schema()],
        "used": 0,
        "turns": 0,
        "seen": [],
        "searches": 0,
        "last": None,
        "fixed": None,
    }


class Model:
    def __init__(self, run):
        self.r = run

    async def ainvoke(self, messages):
        r = self.r
        r.turn += 1
        ident = r.id + f"-d{r.turn:02d}"
        wire = wire_messages(messages)
        if r.turn == r.base["turns"] + 1:
            assert wire[1:] == r.base["wire"][1:]
        fixed = r.base["fixed"] if r.turn == r.base["turns"] + 1 else None
        data = fixed or await asyncio.to_thread(
            call, ident, "actor", payload(wire, r.schemas), **r.meta
        )
        choice = data["choices"][0]
        m = choice["message"]
        r.last_choice = choice
        r.decisions.append(
            {
                "id": ident,
                "turn": r.turn,
                "fixed": bool(fixed),
                "prefix": digest(wire),
                "response": digest(data),
                "finish": choice["finish_reason"],
                "visible": bool(m.get("content")),
                "pending": len(m.get("tool_calls") or []),
            }
        )
        return ai_message(m)


class Agent(SearchAgent):
    def __init__(self, r, config, manual):
        super().__init__(config, manual)
        self.r = r

    async def _async_init(self):
        self._llm = Model(self.r)
        self._initialised = True

    def restore(self, state):
        b = self.r.base
        original = b["wire"]
        assert wire_messages(state.messages)[1:] == original[1:2] and not state.target
        state.messages = decode([wire_messages(state.messages)[0], *original[1:]])
        state.turn = b["turns"]
        state.search_count = b["searches"]
        state.retrieved_docids = list(b["seen"])
        state.last_successful_search_id = b["last"]
        for m in original[2:]:
            if m["role"] == "assistant":
                if m.get("content"):
                    state.raw_response = m["content"]
                state.last_reasoning = m.get("reasoning_content") or ""

    async def route(self, state, text, calls):
        r = self.r
        obs = {
            "visible": bool(text),
            "visible_final": bool(text and _looks_like_final_answer(text)),
            "pending_calls": len(calls),
            "remaining_operations": 50 - r.used,
            "turn": state.turn,
            "finish_reason": r.last_choice["finish_reason"],
        }
        reply = await asyncio.to_thread(
            execute, r.assets["workflow"]["code"], obs, set(), {}.get
        )
        action = reply.get("result")
        r.routes.append(
            {
                "observation": obs,
                "action": action,
                "seconds": reply["seconds"],
                "code_sha256": digest(r.assets["workflow"]["code"]),
            }
        )
        if action == "original":
            return False
        if action == "dispatch" and calls:
            if text:
                state.steps.append({"type": "output_text", "output": [text]})
                state.raw_response = text
            await self._run_tools(state, calls)
        elif action == "finish" and text:
            state.raw_response = text
            state.status = "completed"
        elif action == "continue" and not calls:
            state.messages.append(HumanMessage(content="Continue the current task."))
        else:
            raise ValueError("Router returned invalid action")
        return True

    async def _run_tools(self, state, calls):
        r = self.r
        visible = frozenset(r.seen)
        for c in calls:
            name, args, ident = c["name"], c["args"], c["id"]
            if r.used >= 50:
                text = BUDGET
                r.denials.append({"turn": r.turn, "call": digest(ident)})
            else:
                op = await r.operate(name, args, ident, visible)
                text = op["text"]
                state.steps.extend(
                    [
                        {"type": "tool_call", "tool_name": name, "arguments": args},
                        {"type": "tool_result", "tool_name": name, "output": text},
                    ]
                )
                if name == "search" and op["ok"]:
                    state.last_successful_search_id = ident
            state.messages.append(ToolMessage(content=text, tool_call_id=ident))
        state.search_count = r.base["searches"] + sum(
            x["name"] == "search" and x["ok"] for x in r.ops
        )
        state.retrieved_docids = sorted(r.seen)
        if r.used >= 50:
            state.status = "max_search"

    def _finalise(self, state):
        self.final_state = state
        return super()._finalise(state)


class Run:
    def __init__(self, rid, case, arm, phase, assets, mcp):
        self.id, self.case, self.arm, self.assets, self.mcp = (
            rid,
            case,
            arm,
            assets,
            mcp,
        )
        self.base = begin(case)
        self.used = self.base["used"]
        self.turn = self.base["turns"]
        self.seen = set(self.base["seen"])
        self.schemas = schema_for(self.base["schemas"], arm, assets)
        self.meta = {"run": rid, "case": case, "arm": arm, "phase": phase}
        self.ops = []
        self.decisions = []
        self.routes = []
        self.denials = []
        self.last_choice = {}

    async def operate(self, name, args, tool_id, seen):
        self.used += 1
        ident = self.id + f"-u{self.used:02d}"
        path = FD / "receipts" / (ident + ".json")
        inherited = {x["function"]["name"] for x in self.base["schemas"]}
        impl = (
            "search"
            if name == "search"
            else "reference_or_inherited_read"
            if name == "read_document" and (self.arm == "H" or name in inherited)
            else "transient_python"
            if name == "run_python" and self.arm == "P"
            else "generated"
        )
        request = {
            "name": name,
            "args": args,
            "call_id": tool_id,
            "seen_sha256": digest(sorted(seen)),
        }
        if path.exists():
            rec = read(path)
            assert rec["request"] == request
        else:
            started = time.monotonic()
            rec = {"request": request, "ok": True}
            try:
                if name not in [s["function"]["name"] for s in self.schemas]:
                    raise ValueError("Unavailable tool")
                if name == "search":
                    if (
                        not isinstance(args.get("query"), str)
                        or not args["query"].strip()
                    ):
                        raise ValueError("Empty query")
                    rec.update(await retrieve(self.mcp, args["query"]))
                elif impl == "reference_or_inherited_read":
                    did = args.get("docid")
                    page = args.get("page", 0)
                    if did not in seen:
                        raise ValueError("Document not visible to this task")
                    corpus, tok = reader()
                    source = corpus.get(did)
                    part, more, span, ts, _ = page_of(source, tok, page)
                    rec.update(
                        text=json.dumps(
                            {
                                "docid": did,
                                "page": page,
                                "text": part,
                                "has_more": more,
                            },
                            ensure_ascii=False,
                            separators=(",", ":"),
                        ),
                        ranges=[
                            {"doc": did, "chars": span, "sha256": sha(part.encode())}
                        ],
                        tokens=ts,
                        accesses=[
                            {
                                "id": did,
                                "allowed": True,
                                "source_sha256": sha(source.encode()),
                            }
                        ],
                    )
                else:
                    code, arguments = (
                        (args.get("code"), args.get("arguments", {}))
                        if impl == "transient_python"
                        else (self.assets["tools"][name]["code"], args)
                    )
                    w = await asyncio.to_thread(
                        execute, code, arguments, seen, lambda did: reader()[0].get(did)
                    )
                    value = {k: v for k, v in w.items() if k in ("result", "error")}
                    rec.update(
                        text=json.dumps(
                            value, ensure_ascii=False, separators=(",", ":")
                        ),
                        ok="error" not in value,
                        accesses=w["accesses"],
                        ranges=w["ranges"],
                        code_sha256=digest(code),
                    )
            except (ValueError, SyntaxError, TypeError, KeyError) as exc:
                rec.update(
                    ok=False,
                    text=json.dumps({"error": str(exc)[:250]}, ensure_ascii=False),
                )
            rec["seconds"] = round(time.monotonic() - started, 4)
            immutable(path, rec)
        if name == "search" and rec["ok"]:
            self.seen.update(str(d["docid"]) for d in rec["docs"])
        public = dict(
            id=ident,
            **self.meta,
            turn=self.turn,
            step=self.used,
            name=name,
            ok=rec["ok"],
            call_sha256=digest(tool_id),
            args_sha256=digest(args),
            visible_sha256=sha(rec["text"].encode()),
            receipt_sha256=digest(rec),
            seconds=rec["seconds"],
            accesses=len(rec.get("accesses", [])),
            source_spans=len(rec.get("ranges", [])),
        )
        op_path = FD / "ops" / (ident + ".json")
        if not op_path.exists() or "implementation" in read(op_path):
            public["implementation"] = impl
        immutable(op_path, public)
        self.ops.append(public)
        return rec

    async def go(self):
        p = FD / "runs" / (self.id + ".json")
        if p.exists():
            out = read(p)
            assert out["assets_sha256"] == digest(self.assets)
            return out
        live()
        if (
            not (FD / "system/ready.json").exists()
            or not (FD / "system/sandbox.json").exists()
        ):
            raise RuntimeError("Preflight required")
        started = utc()
        tick = time.monotonic()
        manual = (
            "" if self.case in ("F04", "F05") else MANUAL.read_text(encoding="utf8")
        )
        assert render_system_prompt(manual) == self.base["wire"][0]["content"]
        cfg = SearchAgentConfig(
            llm_model="deepseek-flash",
            llm_api_key="",
            llm_base_url="https://api.deepseek.com",
            user_prompt_template="bcp",
            max_search_limit=50,
            max_turn=50,
            mcp_url="http://127.0.0.1:18081/mcp",
            mcp_transport="sse",
            fd2_checkpoint="",
            reasoning_aware_retrieval=False,
        )
        agent = Agent(self, cfg, experience(manual, self.assets))
        upstream = ""
        final = ""
        fault = None
        status = "unknown"
        official_status = None
        try:
            raw = await loop(bool(self.assets["workflow"]))(
                agent, qid=self.case, question=get_input(self.case), target=""
            )
            official_status = raw.status
            upstream = raw.final_answer
            if raw.status == "error":
                fault = "actor_transport_or_protocol"
            elif raw.status in ("max_search", "max_turn"):
                choice = (
                    await asyncio.to_thread(
                        call,
                        self.id + "-close",
                        "terminal",
                        payload(finish_messages(agent.final_state.messages)),
                        **self.meta,
                    )
                )["choices"][0]
                final = choice["message"].get("content") or ""
                upstream = final
                status = "budget_final" if final.strip() else "unknown"
            elif raw.status == "completed":
                msg = self.last_choice["message"]
                status, final = ordinary_terminal(msg, upstream)
        except TransportUnknown as e:
            fault = str(e)
        result = dict(
            **self.meta,
            base_sha256=digest(self.base["wire"]),
            assets_sha256=digest(self.assets),
            start_utc=started,
            end_utc=utc(),
            seconds=round(time.monotonic() - tick, 4),
            status=status,
            official_status=official_status,
            prior_turns=self.base["turns"],
            prior_operations=self.base["used"],
            turns=self.turn - self.base["turns"],
            operations=self.used - self.base["used"],
            decisions=self.decisions,
            ops=self.ops,
            routes=self.routes,
            denials=self.denials,
            final=final,
            upstream=upstream,
            fault=fault,
        )
        immutable(p, result)
        print(self.id, status, result["turns"], result["operations"], flush=True)
        return result


async def run(rid, case, arm, phase, assets=None):
    async with client() as c:
        return await Run(
            rid, case, arm, phase, EMPTY if assets is None else assets, c
        ).go()
