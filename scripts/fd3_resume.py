"""Re-enter an actual FD3 tool boundary in a private copy of the original upstream loop."""

import asyncio
import dataclasses
import importlib.util
import json
import sys
import time
from functools import lru_cache

from common import ART, canonical, read, sha
from fd2_upstream import VENDOR, evaluation
from fd3_control import rows
from fd3_http import payload, save, send
from fd3_paths import FD, P, iso
from fd3_retrieve import URL, visible_docs
from fd3_run import (
    ArmRun,
    BoundedAgent,
    LoggedModel,
    SearchAgentConfig,
    finish_messages,
    wire_messages,
)
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage


@lru_cache(maxsize=1)
def resumed_arun():
    # The sole source insertion initializes state at the saved boundary. FD2 and its checkout stay read-only.
    path = VENDOR / "src/search_ttl/agent/search_agent.py"
    source = path.read_text(encoding="utf8")
    boundary = '        while state.status == "running":'
    if source.count(boundary) != 1:
        raise ValueError("Unexpected upstream control loop")
    private = FD / "runtime/search_agent_fd3.py"
    private.parent.mkdir(exist_ok=True, parents=True)
    private.write_text(
        source.replace(boundary, "        self.restore_boundary(state)\n\n" + boundary),
        encoding="utf8",
        newline="\n",
    )
    name = "search_ttl.agent._fd3_original_resume"
    spec = importlib.util.spec_from_file_location(name, private)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod.SearchAgent.arun


def decode_boundary(wire):
    if (
        len(wire) < 4
        or [m["role"] for m in wire[:2]] != ["system", "user"]
        or wire[-1]["role"] != "tool"
    ):
        raise ValueError("Not a completed search boundary")
    result = [
        SystemMessage(content=wire[0]["content"]),
        HumanMessage(content=wire[1]["content"]),
    ]
    pending = {}
    seen_ids = set()
    docs = []
    turns = searches = 0
    for m in wire[2:]:
        if m["role"] == "assistant":
            if pending:
                raise ValueError("Unmatched prior tool batch")
            calls = m.get("tool_calls") or []
            if not calls:
                raise ValueError("Ineligible non-tool assistant boundary")
            turns += 1
            parsed = []
            for c in calls:
                if c["id"] in seen_ids or c["function"]["name"] != "search":
                    raise ValueError("Duplicate or non-search call")
                args = json.loads(c["function"]["arguments"])
                if not isinstance(args.get("query"), str):
                    raise ValueError("Invalid original query")
                seen_ids.add(c["id"])
                pending[c["id"]] = args["query"]
                parsed.append(
                    {"name": "search", "args": args, "id": c["id"], "type": "tool_call"}
                )
            result.append(
                AIMessage(
                    content=m.get("content") or "",
                    tool_calls=parsed,
                    additional_kwargs={
                        "fd2_original_assistant": m,
                        "reasoning_content": m.get("reasoning_content") or "",
                    },
                )
            )
        elif m["role"] == "tool":
            if m["tool_call_id"] not in pending:
                raise ValueError("Missing or unpaired tool ID")
            del pending[m["tool_call_id"]]
            windows = visible_docs(m["content"])
            if len(windows) != 5:
                raise ValueError("Unexecuted tool in original prefix")
            searches += 1
            for d in windows:
                n = str(d["docid"])
                if n not in docs:
                    docs.append(n)
            result.append(
                ToolMessage(content=m["content"], tool_call_id=m["tool_call_id"])
            )
        else:
            raise ValueError("Unexpected actor or evaluator content in prefix")
    if pending or wire_messages(result) != wire:
        raise ValueError("Lossy or incomplete wire round-trip")
    return result, turns, searches, docs


def frozen_boundary(item):
    case = item["case"]
    ident = item["decision_id"]
    source = next(r for r in rows("http") if r["id"] == ident)
    p = FD / "http" / (ident + ".request.json")
    if (
        source.get("case") != case
        or source.get("arm") != "O"
        or source["purpose"] != "actor"
        or sha(p.read_bytes()) != source["request_sha256"]
    ):
        raise ValueError("Unverified original request")
    wire = read(p)["messages"]
    decoded, t, s, docs = decode_boundary(wire)
    if (
        sha(canonical(wire)) != source["base_prefix_sha256"]
        or sha(canonical(wire)) != item["prefix_sha256"]
        or t != source["turn"] - 1
    ):
        raise ValueError("Original prefix or turn count differs")
    prior = [
        r
        for r in rows("search")
        if r.get("case") == case
        and r.get("arm") == "O"
        and r["status"] == "ok"
        and r["finished_utc"] <= source["start_utc"]
    ]
    hashes = [sha(m["content"].encode()) for m in wire if m["role"] == "tool"]
    if hashes != [r["visible_sha256"] for r in prior] or len(prior) != s:
        raise ValueError("Tool history differs from executed search receipts")
    if (t, s) != (item["used_decisions"], item["used_searches"]) or min(
        50 - t, 50 - s
    ) <= 0:
        raise ValueError("Ineligible remaining budget")
    return decoded, t, s, docs


class BranchModel(LoggedModel):
    async def ainvoke(self, messages):
        if self.run.turns == 0 and self.run.arm == "R1":
            messages = [*messages, HumanMessage(content=self.run.checkpoint)]
        return await super().ainvoke(messages)


class BranchAgent(BoundedAgent):
    def restore_boundary(self, state):
        msg, t, s, docs = self.run.boundary
        if wire_messages(state.messages) != wire_messages(msg[:2]) or state.target:
            raise ValueError("Initial question, manual or target differs")
        state.messages = list(msg)
        state.turn = t
        state.search_count = s
        state.retrieved_docids = list(docs)
        state.last_successful_search_id = msg[-1].tool_call_id
        # Restore the upstream carried text from the actual prefix; previously emitted
        # interim text affects its empty-output handling even when retrieval is plain.
        for message in msg[2:]:
            if message.type == "ai":
                if message.content:
                    state.raw_response = message.content
                state.last_reasoning = (
                    message.additional_kwargs.get("reasoning_content") or ""
                )

    async def _async_init(self):
        await super()._async_init()
        self._llm = BranchModel(self.run)

    async def _run_tools(self, state, calls):
        await super()._run_tools(state, calls)
        if not self.run.fault and state.search_count >= self.config.max_search_limit:
            state.status = "max_search"


class BranchRun(ArmRun):
    def __init__(self, item, arm, mcp, reminder):
        super().__init__(item["case"], arm, mcp, reminder if arm == "R1" else "")
        self.item = item
        self.boundary = frozen_boundary(item)
        _, t, s, _ = self.boundary
        self.plan = dict(
            self.plan, search_per_arm=min(4, 50 - s), decisions_per_arm=min(4, 50 - t)
        )

    async def go(self):
        path = FD / "runs" / (self.rid + ".trajectory.json")
        if path.exists():
            return read(path)
        started = iso()
        before = time.monotonic()
        _, old_t, old_s, _ = self.boundary
        cfg = SearchAgentConfig(
            llm_model=self.plan["model"],
            llm_api_key="",
            llm_base_url="https://api.deepseek.com",
            user_prompt_template="bcp",
            max_search_limit=old_s + self.plan["search_per_arm"],
            max_turn=old_t + self.plan["decisions_per_arm"],
            mcp_url=URL,
            mcp_transport="sse",
            tool_call_timeout_s=180,
            fd2_checkpoint="",
            reasoning_aware_retrieval=False,
        )
        manual = ART / "experience/deepseek/finder.md"
        if (
            sha(manual.read_bytes())
            != read(P / "config.redacted.json")["manual"]["sha256"]
        ):
            raise ValueError("Manual changed")
        question = read(FD / "runs" / (self.case + ".input.json"))["question"]
        agent = BranchAgent(self, cfg, manual.read_text(encoding="utf8"))
        official = await resumed_arun()(
            agent, qid=self.case, question=question, target=""
        )
        status = official.status
        final = official.final_answer
        if self.fault or status == "error":
            status = (
                "truncated"
                if self.fault == "truncated_model_output"
                else "infrastructure_error"
            )
            final = ""
        elif status in ("max_search", "max_turn"):
            wire = finish_messages(agent.final_state.messages)
            try:
                data = await asyncio.to_thread(
                    send,
                    self.rid + "-close",
                    "terminal",
                    payload(wire),
                    case=self.case,
                    arm=self.arm,
                    checkpoint_seen=False,
                    system_sha256=sha(wire[0]["content"].encode()),
                )
                c = data["choices"][0]
                final = c["message"].get("content") or ""
                status = (
                    "truncated"
                    if c.get("finish_reason") == "length"
                    else "budget_final"
                    if final.strip()
                    else "natural_no_answer"
                )
            except Exception as exc:
                self.fault = str(exc)
                status = "infrastructure_error"
                final = ""
        elif status == "completed" and not final.strip():
            status = "natural_no_answer"
        result = {
            "rid": self.rid,
            "case": self.case,
            "arm": self.arm,
            "start_utc": started,
            "end_utc": iso(),
            "seconds": round(time.monotonic() - before, 3),
            "turns": self.turns,
            "searches": self.searches,
            "official_status": official.status,
            "status": status,
            "fault": self.fault,
            "final_text": final,
            "extracted_answer": evaluation("answer_extract").extract_exact_answer(final)
            if final
            else None,
            "core_trajectory": dataclasses.asdict(official),
            "events": self.events,
            "base_prefix_sha256": self.item["prefix_sha256"],
            "prior_turns": old_t,
            "prior_searches": old_s,
            "added_search_cap": self.plan["search_per_arm"],
            "added_decision_cap": self.plan["decisions_per_arm"],
        }
        save(path, result)
        print(self.rid, status, self.turns, self.searches, flush=True)
        return result
