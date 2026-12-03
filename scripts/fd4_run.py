"""Short continuations of the actual pinned upstream loop, with one branch-local tool table."""

import asyncio
import dataclasses
import importlib.util
import json
import sys
import time
from functools import lru_cache

from common import ART, canonical, read, sha
from fd2_upstream import VENDOR
from fd3_resume import BranchAgent
from fd3_run import Cutoff, SearchAgentConfig, finish_messages, wire_messages
from fd4_history import get_boundary, history
from fd4_http import payload, save, search_schema, send
from fd4_paths import FD, HIST, P, iso, left
from fd4_retrieve import URL, client
from fd4_tools import READ, ArmTools, controller_message, ranked_prefix_document
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage


@lru_cache(maxsize=1)
def resumed_arun():
    # The sole source insertion initializes state at the saved boundary. FD2 and its checkout stay read-only.
    path = VENDOR / "src/search_ttl/agent/search_agent.py"
    source = path.read_text(encoding="utf8")
    boundary = '        while state.status == "running":'
    if source.count(boundary) != 1:
        raise ValueError("Unexpected upstream control loop")
    private = FD / "runtime/search_agent_fd4.py"
    private.parent.mkdir(exist_ok=True, parents=True)
    private.write_text(
        source.replace(boundary, "        self.restore_boundary(state)\n\n" + boundary),
        encoding="utf8",
        newline="\n",
    )
    name = "search_ttl.agent._fd4_original_resume"
    spec = importlib.util.spec_from_file_location(name, private)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod.SearchAgent.arun


class LoggedModel:
    def __init__(self, run):
        self.run = run

    async def ainvoke(self, messages):
        run = self.run
        run.turns += 1
        wire = wire_messages(messages)
        checked = bool(
            run.checkpoint
            and wire[-1]["role"] == "user"
            and wire[-1]["content"] == run.checkpoint
        )
        prefix = wire[:-1] if checked else wire
        ident = run.rid + f"-t{run.turns:02d}"
        meta = {
            "case": run.case,
            "arm": run.arm,
            "turn": run.turns,
            "checkpoint_seen": checked,
            "base_prefix_sha256": sha(canonical(prefix)),
            "system_sha256": sha(wire[0]["content"].encode()),
            "checkpoint_sha256": sha(run.checkpoint.encode()) if checked else None,
        }
        run.events.append({"kind": "decision", "id": ident, **meta})
        run.persist()
        try:
            data = await asyncio.to_thread(
                send, ident, "actor", payload(wire, run.schema), **meta
            )
        except Exception as err:
            run.fault = str(err)
            raise
        choice = data["choices"][0]
        msg = choice["message"]
        run.events[-1]["finish_reason"] = choice.get("finish_reason")
        run.persist()
        if choice.get("finish_reason") == "length":
            run.fault = "truncated_model_output"
            raise Cutoff(run.fault)
        parsed = []
        for call in msg.get("tool_calls") or []:
            f = call["function"]
            parsed.append(
                {
                    "name": f["name"],
                    "args": json.loads(f["arguments"]),
                    "id": call["id"],
                    "type": "tool_call",
                }
            )
        return AIMessage(
            content=msg.get("content") or "",
            tool_calls=parsed,
            additional_kwargs={
                "reasoning_content": msg.get("reasoning_content") or "",
                "fd2_original_assistant": msg,
            },
        )


class DiagnosticAgent(BranchAgent):
    async def _async_init(self):
        self._llm = LoggedModel(self.run)
        self._initialised = True

    def restore_boundary(self, state):
        super().restore_boundary(state)
        for observation in self.run.controller:
            state.messages.append(HumanMessage(content=observation))
        state.search_count += self.run.tools.searches
        state.retrieved_docids = list(
            dict.fromkeys([*state.retrieved_docids, *sorted(self.run.tools.seen)])
        )

    async def _run_tools(self, state, calls):
        run = self.run
        for c in calls:
            name, args, ident = c["name"], c["args"], c["id"]
            if run.tools.used >= run.tools.limit:
                message = "(search budget exhausted; please answer with what you have.)"
            else:
                try:
                    message = await run.tools.execute(name, args, run.turns)
                except Exception as err:  # noqa: BLE001 - an infrastructure failure makes this branch unknown
                    run.fault = "tool_" + type(err).__name__
                    state.status = "infrastructure_error"
                    break
                state.steps.append(
                    {"type": "tool_call", "tool_name": name, "arguments": args}
                )
                state.steps.append(
                    {"type": "tool_result", "tool_name": name, "output": message}
                )
                if name == "search":
                    state.last_successful_search_id = ident
            state.messages.append(ToolMessage(content=message, tool_call_id=ident))
        state.retrieved_docids = list(
            dict.fromkeys([*state.retrieved_docids, *sorted(run.tools.seen)])
        )
        state.search_count = run.item["used_searches"] + run.tools.searches
        if not run.fault and run.tools.used >= run.tools.limit:
            state.status = "max_search"
        run.persist()


def branch_query(case, arm):
    if case == "T03":
        p = read(P / "relation_plan.json")
        orig = HIST / "retrievals" / (p["original_receipt"] + ".json")
        alt = HIST / "prefixes/T03.alternative.json"
    else:
        p = read(P / "relation_control.json")
        orig = history(case) / "retrievals" / (p["original_receipt"] + ".json")
        alt = FD / "prefixes" / (case + ".alternative.json")
    query = read(orig if arm == "Q0" else alt)["query"]
    if sha(query.encode()) != p[arm.lower() + "_sha256"]:
        raise ValueError("Frozen query changed")
    return query


class DiagnosticRun:
    def __init__(self, case, arm, mcp):
        self.case, self.arm, self.rid = case, arm, case + "-" + arm
        self.item, self.boundary = get_boundary(case)
        self.events = []
        self.turns = 0
        self.fault = None
        self.checkpoint = ""
        self.schema = [search_schema()]
        if arm in ("R", "P"):
            self.schema.append(READ)
        self.cap = 8 if arm in ("Q0", "Q1") else 6
        self.tools = ArmTools(
            case,
            arm,
            mcp,
            self.boundary[3],
            min(self.cap, 50 - self.item["used_searches"]),
        )
        self.controller = []

    def persist(self):
        save(FD / "runs" / (self.rid + ".events.json"), self.events + self.tools.events)

    async def observe(self, name, args):
        wire = await self.tools.execute(name, args, 0, controller=True)
        self.controller.append(controller_message(name, args, wire))
        return wire

    async def go(self):
        path = FD / "runs" / (self.rid + ".trajectory.json")
        if path.exists():
            return read(path)
        start, tick = iso(), time.monotonic()
        base = history(self.case)
        question = read(base / "runs" / (self.case + ".input.json"))["question"]
        manual = ART / "experience/deepseek/finder.md"
        if (
            sha(manual.read_bytes())
            != read(P / "sources.lock.json")["manual"]["sha256"]
        ):
            raise ValueError("Changed manual")
        cfg = SearchAgentConfig(
            llm_model=read(P / "plan.json")["model"],
            llm_api_key="",
            llm_base_url="https://api.deepseek.com",
            user_prompt_template="bcp",
            max_search_limit=min(50, self.item["used_searches"] + self.tools.limit),
            max_turn=min(50, self.item["used_decisions"] + self.cap),
            mcp_url=URL,
            mcp_transport="sse",
            tool_call_timeout_s=180,
            fd2_checkpoint="",
            reasoning_aware_retrieval=False,
        )
        status, final, raw = "infrastructure_error", "", None
        try:
            if self.arm in ("Q0", "Q1"):
                await self.observe(
                    "search", {"query": branch_query(self.case, self.arm)}
                )
            elif self.arm == "P":
                did = ranked_prefix_document(wire_messages(self.boundary[0]))
                page = json.loads(
                    await self.observe("read_document", {"docid": did, "page": 0})
                )
                if page.get("has_more"):
                    await self.observe("read_document", {"docid": did, "page": 1})
            agent = DiagnosticAgent(self, cfg, manual.read_text(encoding="utf8"))
            raw = await resumed_arun()(
                agent, qid=self.case, question=question, target=""
            )
            status, final = raw.status, raw.final_answer
            if self.fault or status in ("error", "infrastructure_error"):
                status = (
                    "truncated"
                    if self.fault == "truncated_model_output"
                    else "infrastructure_error"
                )
                final = ""
            elif status in ("max_search", "max_turn"):
                wire = finish_messages(agent.final_state.messages)
                data = await asyncio.to_thread(
                    send,
                    self.rid + "-close",
                    "terminal",
                    payload(wire),
                    case=self.case,
                    arm=self.arm,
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
                if status == "truncated":
                    final = ""
            elif not final.strip():
                status = "natural_no_answer"
        except Exception as exc:  # noqa: BLE001 - persist the partial branch and continue the fixed queue
            self.fault = type(exc).__name__ + ": " + str(exc)[:180]
            status, final = "infrastructure_error", ""
        result = {
            "case": self.case,
            "arm": self.arm,
            "rid": self.rid,
            "start_utc": start,
            "end_utc": iso(),
            "seconds": round(time.monotonic() - tick, 3),
            "base_prefix_sha256": self.item["prefix_sha256"],
            "prior_searches": self.item["used_searches"],
            "prior_decisions": self.item["used_decisions"],
            "status": status,
            "fault": self.fault,
            "turns": self.turns,
            "searches": self.tools.searches,
            "reads": self.tools.reads,
            "tool_limit": self.tools.limit,
            "decision_limit": self.cap,
            "final_text": final,
            "tools": self.tools.events,
            "controller_messages": self.controller,
            "core_trajectory": dataclasses.asdict(raw) if raw else None,
        }
        save(path, result)
        self.persist()
        print(
            self.rid,
            status,
            self.turns,
            self.tools.searches,
            self.tools.reads,
            flush=True,
        )
        return result


async def run_order(order):
    if all((FD / "runs" / (ident + ".trajectory.json")).exists() for ident in order):
        return
    if left() <= 0:
        raise RuntimeError("FD4 is sealed or expired")
    if not (FD / "system/format_ok.json").exists() or read(
        FD / "system/provider.json"
    ) != read(HIST / "system/provider.json"):
        raise RuntimeError("Format or deployment pin missing")
    async with client() as c:
        for ident in order:
            case, arm = ident.split("-")
            if (FD / "runs" / (ident + ".trajectory.json")).exists():
                continue
            if left() <= 0:
                raise RuntimeError("FD4 is sealed or its scheduling window expired")
            fixed = read(P / "plan.json")["ordering"]
            if ident not in fixed:
                if not (P / "fixed_completion.json").exists():
                    raise RuntimeError("Fixed comparisons must be sealed first")
                if case == "T07" and arm == "P":
                    if read(FD / "review/T07-R.blind.json")["necessary"]:
                        raise RuntimeError("Controlled reading is ineligible")
                elif case != read(P / "relation_control.json")["state"][
                    "case"
                ] or arm not in ("Q0", "Q1"):
                    raise ValueError("Unscheduled branch")
            await DiagnosticRun(case, arm, c).go()


if __name__ == "__main__":
    asyncio.run(run_order(sys.argv[1:]))
